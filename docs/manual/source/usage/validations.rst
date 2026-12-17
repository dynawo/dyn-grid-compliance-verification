================
Validation Tests
================

DyCoV implements two distinct types of validation, addressing different
regulatory requirements:

(a) **RMS model validation** — verifies that a dynamic model of the producer's
    installation matches a reference behavior within the tolerances defined by
    RTE (PCS I16).

(b) **Electrical performance verification** — verifies that the installation
    meets the dynamic performance requirements of RTE's grid code, as specified
    in the applicable DTR PCSs.

In both types, the tool runs a series of independent tests organized according
to the DTR's PCS structure. The following tests are currently implemented:

* **RMS model validation (Power Parks)**: PCS I16, structured into:

  - *Zone 1* (unit-level): Fault Ride-Through, Step Response to Control
    Setpoints, and Step Response to Grid Voltage.

  - *Zone 3* (plant-level): Stability of Controls (like I2), Fault
    Ride-Through (like I5), V-sag Ride-Through (like I6), V-surge Ride-Through
    (like I7), Ramp Response to Grid Frequency, and Islanding (like I10).

* **RMS model validation (BESS)**: PCS I16, with the same two zones. From the
  revision of the DTR of 20260723, a storage installation of type B takes the
  Fiche I16.1 and one of type C or D the Fiche I16.2, which simulates in Zone 1
  the tests of the Fiche I18 (see :ref:`pcs-i16-types`).

* **RMS model validation against on-site measurements (Power Parks and
  BESS)**: PCS F16, the second phase of PCS I16, on Zone 3 only, with the
  tests the producer recorded during the commissioning of the installation.

* **Electrical performance (Power Park Modules)**: PCSs I2, I5, I6, I7, and I10.

* **Electrical performance (Battery Energy Storage Systems)**: PCSs I2, I5, I6,
  I7, and I10, and PCS I18 (Grid Forming), whose curves, delivered by the
  producer or simulated on the model of its PGU, are checked against envelopes:
  phase jump, amplitude step of the grid voltage, short-circuit ratio jump and
  frequency variation. From the revision
  of the DTR of 20260723, PCS I5 applies to a storage installation of type B
  alone (see :ref:`pcs-i5`).

* **Electrical performance (Synchronous Machines)**: PCSs I2, I3, I4, I6, I7,
  I8, and I10.

The performance tests for PPM, BESS, and SM share the same launcher
(``dycov performance``). A single PDF report is generated covering all the
PCSs that were run.

For details on how the results of these tests are reported and interpreted,
see:

:ref:`Understanding reports <understanding-reports>`


Conceptual structuring of the tests
-------------------------------------

.. note::
   Please do not skip this section: understanding these concepts will help
   you learn the tool and navigate the results much faster!

All tests share the same conceptual split between the producer's model and the
grid-side model:

* **Producer's model** — the DYD+PAR Dynawo files describing the portion of
  the system electrically located on the producer side of the PDR bus.
  These files are provided by the producer and remain the same across all tests.

* **TSO's model** — the grid-side model, everything electrically located on
  the grid side of the PDR. These files are internal to the tool and change
  from test to test as defined by each PCS in the DTR. Different tests define
  different *benchmarks*: some specify three or four transmission lines,
  while others use a single-line configuration.

In addition to benchmark variations, tests are also run at different
*operating conditions*, which define how each simulation is configured.

This gives rise to the following conceptual hierarchy:

.. code-block::

   launcher
   ├── <PCS a>
   │   ├── <Benchmark j>
   │   │   └── <Operating Condition x>
   │   │       └── <Operating Point>
   │   └── <Benchmark k>
   │       ├── <Operating Condition y>
   │       │   └── <Operating Point>
   │       └── <Operating Condition z>
   │           └── <Operating Point>
   ├── <PCS b>
   │   └── ...
   └── <PCS c>
       └── ...

That is, the launcher runs one or more DTR PCSs (the user may configure which
ones to run or skip). Each PCS runs the tests defined in the DTR. Each test
may consist of one or more benchmark configurations, and for each benchmark
the DTR defines one or more operating conditions, potentially evaluated under
different operating points.

This hierarchy is fundamental to understanding how DyCoV organizes executions
and aggregates results in the final reports.

Operating Conditions (OC)
^^^^^^^^^^^^^^^^^^^^^^^^^

An **Operating Condition (OC)** is the main hierarchical container used to
define a complete simulation scenario. It groups all the parameters required
to execute a test consistently. An Operating Condition includes:

* **Initial operating point**, typically defined by:
  :math:`V`, :math:`P`, and :math:`Q` at the PDR.
* **Event characteristics**, including:
  type of event (e.g. fault, step change),
  timing, duration, and magnitude.
* **Grid-side parameters**, such as:
  Short-Circuit Ratio (SCR), equivalent impedance, or other
  TSO-defined parameters.

Each PCS includes a predefined set of Operating Conditions derived from the
DTR. On the user side, these conditions can be:

* **Overridden**, by modifying specific parameters of an existing OC.
* **Extended**, by defining a new OC derived from an existing one.

Operating Points
^^^^^^^^^^^^^^^^

An **Operating Point** corresponds to the subset of parameters within an
Operating Condition that defines the **initial steady-state of the system**,
typically:

* Voltage :math:`V`
* Active power :math:`P`
* Reactive power :math:`Q`

In practice, Operating Points represent variations of the same simulation
scenario with different initial conditions. Typical examples include:

* :math:`Q = 0` vs. :math:`Q = Q_{max}`
* Different reactance values (e.g. :math:`X_a` vs. :math:`X_b`)
* Different loading levels (e.g. partial vs. full :math:`P_{max}`)

An Operating Condition may therefore include **multiple Operating Points**.

PCS and Benchmark definitions
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

For completeness, the following definitions apply:

* **PCS**  
  A PCS is the set of tests and compliance criteria required to validate either:

  * the producer’s model (**RMS model validation**), or
  * the installation’s electrical dynamic performance (**Electrical performance verification**).

* **Benchmark**  
  A Benchmark defines a specific **TSO-side network configuration**, together
  with the associated event to be simulated (e.g. fault, voltage step). It
  represents the invariant description of the grid model used during the test.

Within this framework:

* A **PCS** contains one or more **Benchmarks**
* Each **Benchmark** is evaluated under one or more **Operating Conditions**
* Each **Operating Condition** may include one or more **Operating Points**

Definition summary
^^^^^^^^^^^^^^^^^^

* **Benchmark** → defines the *grid setup and event*
* **Operating Condition** → defines the *complete simulation scenario*
* **Operating Point** → defines the *initial state of the scenario*


RMS model validation (Power Park Modules)
------------------------------------------

RMS model validation checks that the dynamic response of a PPM model matches
a set of reference curves within the tolerances defined in PCS I16. It always
runs two independent perimeters: Zone 1 (unit-level) and Zone 3 (plant-level).

In Zone 1 the unit under test connects at an internal node of the aggregated
plant model, named **InternalNode1** in DyCoV outputs (the node called *Node1*
in the DTR). The name *PDR* is reserved for the real connection point of the
complete installation to RTE's grid, which is the point used in Zone 3.

The Node2 curves of the Zone 1 reports (currents Ip and Iq and the
voltage magnitude at the converter output) are measured at **InternalNode2**,
the node between the unit and its transformer (the node called *Node2* in the
DTR). Both nodes are labeled in the network schema of each report. These
curves are read from the unit model itself at the converter terminal — the LV
side of the unit's transformer, whether the model holds that transformer or not
— where the voltage does not reach zero during a fault at InternalNode1, unless
the unit has no transformer, as the EPRI Grid Forming converter of Dynawo, whose
Node2 is InternalNode1 itself; samples where it is not available are discarded
rather than turned into a current.

Zone 1 compares six curves in every one of its benchmarks: the voltage at
InternalNode1, the voltage at InternalNode2, the active and reactive power at
the point controlled by the converter, and the currents Ip and Iq at
InternalNode2. The two voltages carry no DTR threshold, so no compliance
check applies to them; the powers and currents are checked against the
``thr_P_*``, ``thr_Q_*``, ``thr_Ip_*`` and ``thr_Iq_*`` threshold families.

In a setpoint step, the figure of the magnitude the step drives also draws the
setpoint, twice: as simulated and as the reference curves declare it. The two
should lie on top of each other; when they do not, the reference curves were
obtained with a different setpoint from the one the test applies. The active
and reactive power setpoints drive the power at the point the converter
controls, and the voltage setpoint the voltage there: at InternalNode2 when
``ConverterLVControl`` is true or the unit takes its references behind a
transformer of its own, as the droop Grid Forming converter of Dynawo does, at
InternalNode1 otherwise.

Reference curves are always required. The producer response can come from
Dynawo simulations or from producer-provided curves.


PCS I16
^^^^^^^

The test cases are grouped into two PCS corresponding to the two validation
zones. The simulated events cover reference tracking and disturbance rejection,
including three-phase faults. For Zone 3, two extreme values of the grid
connection impedance :math:`X_{sc}` are often considered — :math:`X^{min}_{sc}`
and :math:`X^{max}_{sc}` — representing the minimal and maximal Short-Circuit
Level at the connection point.

Each row in the table below corresponds to a single Operating Condition (OC),
defined by an operating point (OP), event parameters, and grid parameters.

.. list-table:: Predefined benchmarks for Zone 1 (unit-level).
    :header-rows: 2

    * - Benchmark
      - Operating Conditions
      -
      -
    * -
      - OP
      - event params.
      - grid params.
    * - 3-ph fault
      - :math:`U_n,\ P_{max},\ Q=0`
      - :math:`T_{clear}=150ms`
      - SCR=3
    * -
      - :math:`U_n,\ P_{max},\ Q=0`
      - :math:`T_{clear}=150ms`
      - SCR=10
    * -
      - :math:`U_n,\ P_{max},\ Q_{min}`
      - :math:`T_{clear}=150ms`
      - SCR=3
    * -
      - :math:`U_n,\ P_{max},\ Q=0`
      - :math:`\text{Hi-Z }(V_r=0.5U_n),\ T_{clear}=800ms`
      - SCR=3
    * -
      - :math:`U_n,\ P_{max},\ Q=0`
      - :math:`\text{Hi-Z }(V_r=0.3U_n),\ T_{clear}=500ms`
      - SCR=3
    * -
      - :math:`U_n,\ P_{max},\ Q=0`
      - :math:`T_{clear}=\infty`
      - SCR=10
    * -
      - :math:`U_n,\ P_{max},\ Q=0`
      - :math:`\text{Hi-Z }(V_r=0.5U_n),\ T_{clear}=\infty`
      - SCR=10
    * - setpoint step
      - :math:`U_n,\ P_{max},\ Q=0`
      - :math:`{\Delta}V^{sp}=+5\%U_n`
      - SCR=3
    * -
      - :math:`U_n,\ P_{max},\ Q_{min}`
      - :math:`{\Delta}P^{sp}=-5\%P_{max}`
      - SCR=3
    * -
      - :math:`U_n,\ P_{max},\ Q=0`
      - :math:`{\Delta}Q^{sp}=-5\%Q_{max}`
      - SCR=3
    * - grid V step
      - :math:`0.95U_n,\ 0.5P_{max},\ Q_{min}`
      - :math:`{\Delta}V=+10\%U_n`
      - SCR=10
    * -
      - :math:`1.05U_n,\ 0.5P_{max},\ Q_{max}`
      - :math:`{\Delta}V=-10\%U_n`
      - SCR=10

.. list-table:: Predefined benchmarks for Zone 3 (plant-level).
    :header-rows: 2

    * - Benchmark
      - Operating Conditions
      -
      -
    * -
      - OP
      - event params.
      - grid params.
    * - U-setpoint step
      - :math:`U_n,\ P_{max},\ Q=0`
      - :math:`+2\%\ U_n`
      - :math:`X_{min}`
    * -
      - :math:`U_n,\ P_{max},\ Q=0`
      - :math:`+2\%\ U_n`
      - :math:`X_{max}`
    * - P-setpoint step
      - :math:`U_n,\ P_{max},\ Q=0`
      - :math:`-40\%\ P_{max}`
      - :math:`X_{max}`
    * -
      - :math:`U_n,\ 0.6P_{max},\ Q=0`
      - :math:`+40\%\ P_{max}`
      - :math:`X_{max}`
    * - Q-setpoint step
      - :math:`U_n,\ P_{max},\ Q=0`
      - :math:`+10\%\ P_{max}`
      - :math:`X_{max}`
    * -
      - :math:`U_n,\ P_{max},\ Q=0`
      - :math:`-20\%\ P_{max}`
      - :math:`X_{max}`
    * - 3-ph fault
      - :math:`U_n,\ P_{max},\ Q=0`
      - :math:`T_{clear}=85\ or\ 150ms`
      - :math:`X_{max}`
    * - V-dip
      - :math:`U_n,\ P_{max},\ Q=0`
      - specified V profile
      - :math:`X_{min}`
    * - V-swell
      - :math:`U_n,\ P_{max},\ Q_{max}`
      - specified V profile
      - :math:`X_{min}`
    * -
      - :math:`U_n,\ P_{max},\ Q_{min}`
      - specified V profile
      - :math:`X_{min}`
    * - grid :math:`{\omega}` ramp
      - :math:`U_n,\ P_{max},\ Q=0`
      - :math:`{\Delta}{\omega}=+0.5Hz\ in\ 250ms`
      - SCR=3
    * - islanding
      - :math:`U_n,\ 0.8P_{max},\ Q=0`
      - :math:`{\Delta}\ PQ = [+0.1,\ +0.04]P_{max}`
      - ---

.. image:: figs_pcs/circuit_z1.*
   :width: 70%
   :alt: network setup for PCS I16 Zone 1
   :align: center

.. _pcs-i16-types:

Versions of PCS I16 for storage
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

From the revision of the DTR of 20260723, the Fiche I16 of a storage
installation comes in two versions, by the category of the installation, which
the tool computes as the DTR does from the connection voltage and the maximum
power at injection of the INI file of Zone 3. The tables above are those of the
base revision as the fiche of a PPM gives them; that of a storage unit runs
the same tests, each once, three of them absorbing its maximum power at
consumption (the fault at SCR 10, the impedant fault of 500 ms and the step of
the voltage setpoint) and the drop of the grid voltage absorbing half of it,
while the others inject its maximum power at injection, or half of it for the
rise of the grid voltage. Under the revision 20260723 a
storage installation of type B takes the Fiche I16.1, which is those tables
with the changes the delta of that revision writes. The version for types C and
D (Fiche I16.2), for the storage units the Fiche I18 asks to be Grid Forming,
differs from the Fiche I16.1 in that:

* Zone 1 runs the setpoint steps on a grid of short-circuit ratio 2, has
  neither the faults nor the steps of the grid voltage of type B, and simulates
  the tests of the Fiche I18 (Grid Forming), described below;
* Zone 3 repeats the step of the voltage setpoint of the Fiche I2, with the
  steps of the active and reactive power setpoints in its conditions, and the
  Fiches I6, I7 and I10, so it has no fault of the Fiche I5; nor does it run
  the ramp of the grid frequency, the case of Zone 1 that type B runs in
  Zone 3, which the Fiche I16.2 does not have;
* the curves are filtered at 30 Hz instead of 15 Hz, given the response
  dynamics of Grid Forming units, with a common sampling interval of 1 ms.

The version Type C/D is a ``TypeCD.ini`` in the directory of the delta of each
PCS in the revision ``20260723``, which patches the description of type B that
revision gives the PCS, its delta when it writes one: every section and key the
version leaves out is that of type B. A run that selects an earlier revision
of the DTR validates a storage installation of any type against the Fiche I16
of that revision, which has no Fiche I18 to repeat. The examples
``BESS/GridFormingDroop`` and ``BESS/GridFormingEpri`` are storage
installations of type C, a Grid Forming converter of Dynawo in Zone 1, and
``BESS/WECC`` one of type B.

The tests of the Fiche I18 keep the names of its scenarios, and each one is run
from the operating points of the fiche, at InternalNode1, the active power in pu
of Pn, the maximum active power of Zone 1, which the points of consumption take
as well:

.. list-table:: Tests of the Fiche I18 in Zone 1 of the version Type C/D.
   :header-rows: 1
   :widths: 22 40 18 20
   :class: longtable

   * - Tests
     - Event at the infinite bus
     - SCR
     - Operating points
   * - ``S_VolAngStep1``–``12``
     - phase jump of :math:`\pm0.3\,(X_{eff}+X_{grid})` or
       :math:`\pm0.6\,(X_{eff}+X_{grid})` rad
     - 2, 10, 20
     - OC1–OC5
   * - ``S_VolAmpStep1``–``6``
     - voltage step of :math:`\pm0.15\,(X_{eff}+X_{grid})` pu
     - 2, 10, 20
     - OC1–OC7
   * - ``S_SCRup1``, ``S_SCRdown1``
     - a line in parallel with the grid closes (2 → 20) or opens (20 → 2)
     - 2, 20
     - OC2–OC5
   * - ``S_Rocof1``–``12``
     - ramps of the frequency from 49.5 or 50.5 Hz, at :math:`\pm0.5` Hz/s for
       3 s or :math:`\pm2` Hz/s for 0.5 s
     - 2, 10, 20
     - OC1–OC5
   * - ``S_Fault4``–``6``
     - three-phase fault, bolted for 150 ms, or leaving 0.5 pu for 600 ms or
       0.3 pu for 300 ms
     - 2, 10, 20
     - OC1–OC5

The operating points are OC1 (:math:`P = 0`), OC2 (:math:`0.5\,P_n`), OC3
(:math:`-0.5\,P_n`), OC4 (:math:`0.95\,P_n`), OC5 (:math:`-0.95\,P_n`), OC6
(:math:`P = 0`, :math:`Q = -Q_{max}`) and OC7 (:math:`P = 0`,
:math:`Q = Q_{max}`), with :math:`Q = 0` and :math:`U = U_n` otherwise.
:math:`X_{eff}` is the effective reactance of the ideal converter of the Fiche
I18, 0.27 pu, which the PCS fixes as ``Xeff`` whatever the unit's (a
description of the user may give it another value), and
:math:`X_{grid} = 1/SCR`, both in pu of the nominal apparent power of the unit.
The fiche asks for every test with OC2 and OC3, and for the others only when
they drive the unit into current limitation, which the tool does not check on
a model: the PCS runs them at OC1, OC4 and OC5, and at OC6 and OC7 of the steps
of the grid voltage, only when ``run_OC1``, ``run_OC4``, ``run_OC5``,
``run_OC6`` or ``run_OC7`` is ``true`` in its ``[PCS_RTE-I16z1]`` section. They
are empty as shipped, so those points are not run; set them to ``true`` in that
section of ``config.ini``, or of a description of your own of the PCS, for the
operating points at which the unit reaches current limitation. That is the
producer's to declare, so the report does not count it as a departure from the
norm. The log names the operating conditions it leaves out. The jumps of the
short-circuit ratio leave OC1 out whatever ``run_OC1`` says: with no power the
jump moves no current, so it never drives the unit into current limitation and
leaves no response to validate. The reference curves of the examples
``BESS/GridFormingDroop`` and ``BESS/GridFormingEpri`` cover OC2 and OC3 only, so
turning on another point with them ends its tests as missing their reference
curves.

Some scenarios of the Fiche I18 are not run as its tables give them, as RTE
reads them. Its unbalanced faults (``S_Fault1`` to ``S_Fault3``) are left out:
the model is validated on the positive sequence alone, as the Fiche I16.2
states. ``S_Fault7``, which its list of tests names and its table of faults does
not define, is left out too. And ``S_VolAngStep12`` jumps by
:math:`-0.6\,(X_{eff}+X_{grid})`, the opposite of ``S_VolAngStep11``, as every
even step of the series does, where the table of the fiche prints the same
positive jump as for ``S_VolAngStep11``. The unit runs as delivered, as RTE
asked: the controls of the voltage and of the frequency the Fiche I18 switches
off are not switched off, those of the unit included.

A unit whose model has no input for the frequency reference of the network,
such as the EPRI Grid Forming converter of Dynawo, sees the frequency of the
grid as the rotation of its voltage: in the ramps of the frequency, the phase of
the infinite bus turns with it.

The response of a test of the Fiche I18 is checked with the setpoint tracking
criterion of the Fiche I16.2, the errors before, during (for a ramp of the
frequency) and after the event, with 20 ms excluded after each change, and the
steady-state error after it. The tracked magnitude is the active current at
InternalNode2, or the reactive current there for a step of the grid voltage,
which each test names with ``tracked_magnitude``; since the event steps no
setpoint, the errors before, during and after the event are relative to the
step of the reference response, the same against which its step-response
indicators are measured: the change of the reference for a step of the grid
voltage, its peak for the transients; the steady-state error stays in pu. The tracked
magnitude is also checked for its step-response indicators: a step of the grid
voltage steps the reactive current, which is checked for its rise and settling
times and overshoot as a setpoint step is, against the change of the reference,
its reaction time reported without a verdict; the other tests are transients
the active current returns from, which have neither a reaction nor a rise time,
and are checked for their settling time and overshoot against the peak of the
reference response, with ``transient_response``. The faults are checked with the criteria of the faults
of type B.

Dynawo initialises a model at the nominal frequency, so a ramp of the frequency
starting at 49.5 or 50.5 Hz reaches that frequency with a slow ramp over the
first half of the time before the event, which leaves the unit the second half
to settle at it. The test starts from the power the unit settles at then: with
a frequency droop, the power of the operating point and the part the deviation
of the frequency adds to it.


PCS F16
^^^^^^^

PCS F16 is the second phase of the open phasor model validation: the model is
compared against the on-site measurements recorded during the commissioning
tests of the installation, at the connection point (Zone 3). The fiche
selects no test of its own: the producer proposes the on-site tests, RTE
approves them, and the recorded signals are the reference. It only fixes two
things, and those are what the tool ships:

* the active power levels every test runs at — minimum, 50% of the maximum
  and maximum injection for a PPM; maximum and 50% consumption, 50% and
  maximum injection for a BESS. The minimum is declared in ``Producer.ini``
  as ``p_min_injection`` (``p_min_consumption`` for the consumption mode),
  in MW, 0 when absent; in the input workbook, these are the
  ``Pmin_injection_PDR`` and ``Pmin_soutirage_PDR`` rows of the ``Zone3``
  sheet;
* the errors it tolerates on the controlled magnitude — MXE/ME/MAE of
  0.05/0.03/0.04 before and after the event and 0.1/0.05/0.07 during it,
  configured as ``thr_FT_reftrack_*`` in the ``[GridCode]`` section. The PCS
  names that family in its description, ``setpoint_tracking_thresholds = FT``,
  which is what selects the table; PCS I16 keeps its own whatever the
  reference curves are.

The inputs of PCS F16 are the Zone 3 model of the installation and the
records of its commissioning tests; no Zone 1 model is needed. The tests
themselves are declared by the producer, with their records, in an
``F16Description.ini`` delivered at the root of the reference curves
directory. DyCoV takes it as the user description of ``PCS_RTE-F16z3``, the
PCS the file names in its ``[PCS-Benchmarks]``: one benchmark per kind of
recorded test, one operating condition per active power level, the grid and
the event of each one, the compliance tests to apply and the figures to
draw. The shipped ``PCSDescription.ini`` of ``PCS_RTE-F16z3`` declares no
test; a template of ``F16Description.ini`` ships next to it, and DyCoV
leaves a copy of it at start-up in the user configuration, under
``templates/PCS/model/<technology>/PCS_RTE-F16z3/F16Description.ini``, to
copy next to the reference curves and complete. A PCS that declares no
test is left out of the run, and every declared test is reported with a
template shared by all of them.

The tutorial *Declaring the on-site tests of PCS F16* walks through the
declaration step by step; every key it can carry is described in
:ref:`The F16 declaration file <f16-description>`, and the tests it can
activate in :ref:`Compliance tests <compliance-tests>`. The ``Wind/IECB2015`` and
``BESS/WECC`` examples carry such declarations, invented for the example,
with records anonymized from the tool's own simulations.


Electrical performance verification  (Power Park Modules)
---------------------------------------------------------

Electrical performance verification for PPMs checks compliance with the dynamic
performance requirements of the applicable DTR PCSs. No reference curves are
required — the tool evaluates the producer response directly against the PCS
criteria.

The producer response can come from Dynawo simulations or from
producer-provided curves.

PCS I2
^^^^^^^

.. note::
   The DTR specifies that this PCS applies to PPM classes: B, C, D, and Offshore.

Checks for compliant behavior of the generator under a step change in the
setpoint of the voltage control.

.. image:: figs_pcs/circuit_I2PPM.*
   :width: 70%
   :alt: network setup for PCS I2 (PPMs)
   :align: center

.. note::
   This test does not yet implement the calculations of *control stability
   margins*. These will be included once Dynawo incorporates the necessary
   algorithms.


.. _pcs-i5:

PCS I5
^^^^^^^

.. note::
   The DTR specifies that this PCS applies to PPM classes: B, C, D, and Offshore.
   For a storage installation it applies to types B, C and D up to the revision
   of the DTR of 20251013, and to type B alone from the revision of 20260723. The
   tool computes the category as the DTR does, from the connection voltage and
   the maximum power at injection of the INI of the producer, and under that
   revision leaves PCS I5 out of the verification of a storage installation of
   type C or D, which the log says.

Checks for compliant behavior under a symmetric three-phase fault at one of
the four transmission lines (at 1% distance from the PDR). The PPM should
remain connected and supply the required reactive injection.

.. image:: figs_pcs/circuit_I5PPM.*
   :width: 70%
   :alt: network setup for PCS I5 (PPMs)
   :align: center


PCS I6
^^^^^^^

.. note::
   The DTR specifies that this PCS applies to PPM classes: B, C, D, and Offshore.

Checks for compliant behavior under a severe voltage drop at the PDR bus
(simulating the effect of a fault).

.. image:: figs_pcs/circuit_I6PPM.*
   :width: 70%
   :alt: network setup for PCS I6 (PPMs)
   :align: center


PCS I7
^^^^^^^

.. note::
   The DTR specifies that this PCS applies to PPM classes: B, C, D, and Offshore.

Checks for compliant behavior under a severe overvoltage at the PDR bus
(simulating the effect of a fault being cleared in the network).

.. image:: figs_pcs/circuit_I7PPM.*
   :width: 70%
   :alt: network setup for PCS I7 (PPMs)
   :align: center


PCS I10
^^^^^^^^

.. note::
   The DTR specifies that this PCS applies to PPM classes: B, C, D, and Offshore.

Checks for compliant behavior under an islanding event, where the PPM is left
as the only generating system sustaining the frequency of its subnetwork. Since
the DTR assumes the PPM technology is grid-following, a fictitious synchronous
condenser unit provides inertia and frequency reference for the island.

.. image:: figs_pcs/circuit_I10PPM.*
   :width: 70%
   :alt: network setup for PCS I10 (PPMs)
   :align: center


Electrical performance verification  (Battery Energy Storage Systems)
---------------------------------------------------------------------

A storage unit is given the PCS I2, I5, I6, I7 and I10 of a Power Park Module,
each operating condition both injecting and consuming. Under the revision of
the DTR of 20260723, an installation of type C or D is given PCS I18 too, and
no longer PCS I5, which that revision keeps for type B.

PCS I18
^^^^^^^

PCS I18 checks the Grid Forming capability of a storage unit of type C or D
at its PGU terminals, the Node 1 of the Zone 1, from the revision of the DTR
of 20260723, which adds the fiche: a run on an earlier revision, or for an
installation of another type, leaves it out. The producer delivers the curves
of each test (``dycov performance -c``), or DyCoV simulates them on the model of
the PGU, which a verification run on a model (``-m``) finds in the ``Zone1``
subdirectory of the model, laid out as in a model validation; a model without
it leaves the tests out. DyCoV checks the curves against the envelopes of the
test and the damping criterion of the fiche. The envelopes are the output of ``dycov generate_gfm_envelopes`` given
with ``-g``, or are generated from the ``[GFM Parameters]`` of the INI file of
the producer. The tests, their envelopes and their criteria are described in
:ref:`Grid Forming tests in the performance verification <gfm_performance>`.


Electrical performance verification  (Synchronous Machines)
-----------------------------------------------------------

Electrical performance verification for synchronous machines follows the same
structure as for PPMs. The producer response can come from Dynawo simulations
or from producer-provided curves.


PCS I2
^^^^^^^

Checks for compliant behavior under a step change in the setpoint of the
generator's voltage control.

.. image:: figs_pcs/circuit_I2SM.*
   :width: 70%
   :alt: network setup for PCS I2 (SMs)
   :align: center

.. note::
   This test does not yet implement the calculations of *control stability
   margins*. These will be included once Dynawo incorporates the necessary
   algorithms.


PCS I3
^^^^^^^

.. note::
   The DTR specifies that this PCS applies only to generator classes: B, C, D.

Checks for compliant behavior under a sudden change in the admittance of the
network connection — specifically, the loss of one of three transmission lines
(a 33% loss in branch admittance).

.. image:: figs_pcs/circuit_I3SM.*
   :width: 70%
   :alt: network setup for PCS I3 (SMs)
   :align: center


PCS I4
^^^^^^^

.. note::
   The DTR specifies that this PCS applies to generator classes: B, C, D.

Checks for compliant behavior under a symmetric three-phase fault at one of
the four transmission lines (at 1% distance from the PDR).

.. image:: figs_pcs/circuit_I4SM.*
   :width: 70%
   :alt: network setup for PCS I4 (SMs)
   :align: center


PCS I6
^^^^^^^

.. note::
   The DTR specifies that this PCS applies to generator classes: B, C, D.

Checks for compliant behavior under a severe voltage drop at the PDR bus.

.. image:: figs_pcs/circuit_I6SM.*
   :width: 70%
   :alt: network setup for PCS I6 (SMs)
   :align: center


PCS I7
^^^^^^^

.. note::
   The DTR specifies that this PCS applies to generator classes: B, C, D.

Checks for compliant behavior under a severe overvoltage at the PDR bus.

.. image:: figs_pcs/circuit_I7SM.*
   :width: 70%
   :alt: network setup for PCS I7 (SMs)
   :align: center


PCS I8
^^^^^^^

.. note::
   The DTR specifies that this PCS applies to generator classes: B, C, D.

Checks for compliant behavior under a severe loss of load in the bulk
transmission network (7 GW out of 307 GW). The network side is modeled by a
large generator (340 GVA) and two large loads (300 and 7 GW).

.. image:: figs_pcs/circuit_I8SM.*
   :width: 70%
   :alt: network setup for PCS I8 (SMs)
   :align: center


PCS I10
^^^^^^^^

.. note::
   The DTR specifies that this PCS applies to generator classes: B, C, D.

Checks for compliant behavior under an islanding event where the generator is
left as the only synchronous machine sustaining the frequency of its
subnetwork. The generator should maintain stability until the restoration
process re-synchronizes the subnetwork with the bulk transmission network.

.. image:: figs_pcs/circuit_I10SM.*
   :width: 70%
   :alt: network setup for PCS I10 (SMs)
   :align: center


.. _step-response-characteristics:

Step-response Characteristics
-------------------------------

Several compliance criteria are based on reaction time, rise time, settling
time, and overshoot. These definitions follow exactly the IEC standard, in the
RMS model validation tests and in the Electrical performance verification alike:
the rise time runs from the reaction time (the 10 % crossing) to the 90 % crossing,
and the overshoot is measured after the event in the direction of the step.

The figure below, taken from IEC 61400-21-1 (Section 3, Terms and definitions),
illustrates these step-response characteristics:

.. image:: figs_iec/step_response_characteristics.png
   :width: 70%
   :alt: Step-response Characteristics
   :align: center