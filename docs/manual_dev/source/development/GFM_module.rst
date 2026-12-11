================================
GFM Envelope Generation Module
================================

Overview
--------

The Grid-Forming (GFM) Envelope Generation Module computes and visualizes the
theoretical dynamic response envelopes of a GFM asset under various simulated
grid events. No network model nor Dynawo simulation is involved.

Given a set of GFM unit parameters (damping, inertia, effective reactance),
the module computes the dynamic response of the unit, from closed-form
solutions or, for the phase jumps of ``PCS_RTE-IGFM1``, by simulating its
transfer function, and generates a nominal response signal together with
upper and lower tolerance envelopes. These envelopes account for the
parametric variations in **Damping (D)** and **Inertia (H)** that characterize
the uncertainty band of the GFM response.

The module handles four disturbance families:

* **Phase Jump** — active current response to a sudden grid voltage angle change.
* **Amplitude Step** — reactive current response to a grid voltage amplitude step.
* **RoCoF** (Rate of Change of Frequency) — active power response to a
  frequency ramp, or active current response when the PCS names it with
  ``envelope_magnitude``, as the Fiche I18 does.
* **SCR Jump** (Short-Circuit Ratio Jump) — active current response to a sudden
  change in grid impedance.

For each disturbance, the module exports semicolon-separated **CSV files**
with the time-series data, and generates both static **PNG** figures (via
Matplotlib) and interactive **HTML** figures (via Plotly).


Code architecture
------------------

The module is organized around a clear separation of concerns; the per-event
flowcharts of the sections below (from ``docs/manual_dev/GFM_Flowchart/``)
show how each calculator runs.

Orchestration layer
^^^^^^^^^^^^^^^^^^^^

``generator.py`` is the main entry point. The ``GFMGeneration`` class manages
the entire execution: it identifies which Producer/PCS combinations need to be
run, prepares the task list, and dispatches them — either sequentially or in
parallel using Python's ``multiprocessing`` library.

``gfm.py`` contains the ``GridForming`` class, which handles a *single*
simulation case. It coordinates the process for one specific event: it obtains
the envelopes, by invoking the appropriate calculator or by reading back those
of a previous generation, checks the producer curves against them when they
are given, or those it simulates on the model of the PGU
(``verification/model_curves.py``), and calls the output functions to save the
results.

The performance verification of a storage (``validate/validation.py``) runs the
same pipeline for every producer: the Grid Forming PCS of ``gfm/BESS`` join the
PCS of ``performance/BESS``, and ``_check_grid_forming_pcs`` generates them, with
a ``GFMParameters`` by producer that names its curves, or its model, and, when
``-g`` is given, the directory of its envelopes. On a model,
``Zone1Simulation`` simulates each test as the Zone 1 of the Fiche I16 (Type
C/D) simulates its events, with a description of the user of that PCS that
gives it the operating point, the short-circuit ratio, in the base of Pnom, and
the event of the I18 test.

Parameter and data management
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

``parameters.py`` defines the ``GFMParameters`` class, which reads all
configuration settings for a given run — grid conditions, producer
characteristics, and event definitions. It holds the run the tests belong to,
an envelope generation or a performance verification, whose working and output
directories they use, rather than creating directories of its own.

``producer.py`` defines the ``GFMProducer`` class, which parses the
producer's INI file to extract the GFM unit's specific parameters. It reads
the INI file it is given, so a performance verification hands it the INI file
of each producer.

Core logic: the calculator module
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

This is where the mathematical modeling lives. The structure follows the
**factory + abstract base class** pattern:

* ``calculator_factory.py`` — a simple factory function ``get_calculator``
  that returns the right calculator instance for the requested event type.

* ``gfm_calculator.py`` — defines the abstract base class ``GFMCalculator``,
  which establishes a common interface and provides shared helper methods
  (see :ref:`gfm_abc` below).

* Concrete calculators, one per disturbance family and two for the phase jump:

  * ``phase_jump.py`` (``PhaseJump``) — active current response to a phase jump,
    from the closed-form solutions of the swing equation.

    .. image:: ../../GFM_Flowchart/phase_jump.*
       :width: 70%
       :align: center
       :alt: Phase Jump calculation flowchart

  * ``phase_jump_transfer_function.py`` (``PhaseJumpTransferFunction``) — active
    current response to a phase jump, simulated from the transfer function of
    the converter as in RTE's notebook. ``PCS_RTE-IGFM1`` uses it; any other
    phase jump PCS keeps ``PhaseJump`` unless it names this one.

    .. image:: ../../GFM_Flowchart/phase_jump_transfer_function.*
       :width: 70%
       :align: center
       :alt: Phase Jump from the transfer function calculation flowchart

  * ``amplitude_step.py`` (``AmplitudeStep``) — reactive current response to
    a voltage amplitude step.

    .. image:: ../../GFM_Flowchart/amplitude_step.*
       :width: 70%
       :align: center
       :alt: Amplitude Step calculation flowchart

  * ``rocof.py`` (``RoCoF``) — active power response to a frequency ramp.

    .. image:: ../../GFM_Flowchart/RoCoF.*
       :width: 70%
       :align: center
       :alt: RoCoF calculation flowchart

  * ``scr_jump.py`` (``SCRJump``) — active power response to an SCR jump.
    Each variation of D and H takes the response of its own regime, as in the
    RoCoF, and an underdamped one adds the bounds of its oscillation to the
    envelopes whatever the regime of the others.

    .. image:: ../../GFM_Flowchart/SCRJump.*
       :width: 70%
       :align: center
       :alt: SCR Jump calculation flowchart

Output and visualization
^^^^^^^^^^^^^^^^^^^^^^^^^

``outputs.py`` handles all file I/O. It saves data to CSV and generates both
PNG and HTML figures. A notable feature is intelligent signal trimming, which
removes unnecessary steady-state portions from the plots to keep them focused
on the transient of interest. Next to the CSV file, ``results.json``
describes the envelopes (the current they bound, EMT or RMS, the duration of
the event and the parameters of the test), which ``read_envelopes`` reads
back with the CSV file when a performance verification is given the envelopes.

``report.py`` writes the page of each test and the section of each PCS:
``create_pdf`` compiles the report of an envelope generation, and
``prepare_pcs_report`` adds a section to the report of a performance
verification.

The ``verification/`` subpackage holds ``curves_compliance.py``, which checks
the producer curves of a test against its envelopes and the damping criterion
of the DTR Fiche I18, and ``functional_tests.py``, which compares a run's
envelopes against verified baseline CSVs; the latter backs the ``-t`` flag of
``dycov generate_gfm_envelopes``.


Execution flow
--------------

The following steps describe the full process for a single simulation case,
from invocation to output:

.. image:: ../../GFM_Flowchart/main_flow.*
   :width: 70%
   :align: center
   :alt: Main execution flow

1. An instance of ``GFMGeneration`` is created, which sets up the working
   directories.
2. The generator determines which Producer/PCS combinations need to be run.
3. ``GFMGeneration.generate()`` starts the process, sequentially or in
   parallel.
4. For each task, ``GridForming.generate()`` is invoked.
5. A ``GFMParameters`` object is configured for the specific case.
6. ``calculator_factory`` returns the correct calculator instance.
7. The calculator's ``calculate_envelopes()`` method performs the computation.
8. Results are passed to ``outputs.py`` to generate CSV, PNG, and HTML files.
9. ``report.create_pdf`` compiles the PDF report from the pages of the tests.
10. The generated files are copied to the output directory, and the temporary
    working directories are removed.


.. _gfm_abc:

In depth: the GFMCalculator base class
---------------------------------------

``GFMCalculator`` provides the shared foundation for all event calculations.

Abstract interface
^^^^^^^^^^^^^^^^^^^

Every concrete calculator must implement two methods:

* ``get_plot_parameter_names()`` — returns the list of parameters to display
  on the figures for this event type.
* ``calculate_envelopes()`` — the main entry point for the calculation.

Key helper methods
^^^^^^^^^^^^^^^^^^^

``_check_time_array()``
    Rejects a time vector the envelopes cannot be calculated on: one that is
    not a one-dimensional array of floats or signed integers, has fewer than two
    points, or is not finite, strictly increasing and evenly spaced, as the
    delays of the calculators assume. The amplitude step, RoCoF and SCR jump
    calculators call it before anything else.

``_natural_frequency()``
    Computes the natural frequency of the swing equation of the unit on the
    grid, from which a calculator derives the damping ratio of each set of
    D and H.

``_delay_by_emt()`` and ``_apply_delay()``
    Shift a signal in time, holding a constant value meanwhile: the first one
    by the EMT delay, holding the signal's initial value, which is how the
    amplitude step and RoCoF calculators turn RMS envelopes into EMT ones.
    The other calculators call ``_apply_delay()`` with values of their own: in
    EMT mode ``PhaseJumpTransferFunction`` holds P0 in its response and, in its
    envelopes, the span from P0 to the values they start from after the delay
    (``_delay_by_emt_from_p0()``).

``_calculate_epsilon_initial_check()``
    Computes the **damping ratio** :math:`\varepsilon` to determine whether
    the system response is overdamped (:math:`\varepsilon \ge 1`) or
    underdamped (:math:`\varepsilon < 1`). This drives the branching between
    the two analytical solution paths.

``_get_time_tunnel()``
    Calculates a time-dependent tolerance band that grows exponentially after
    the event, representing the uncertainty corridor around the nominal
    response.

``_limit_power_envelopes()``
    Turns the computed envelopes into powers and clips one of them to the
    unit's operational limits (``p_min_injection``, ``p_max_injection``) and the
    other to the MOIS limits (``PminMOISTunnel``, ``PmaxMOISTunnel``).

Concrete calculator pattern
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

The ``PhaseJump``, SCR jump and RoCoF calculators follow the same internal
structure:

1. **Initialization** — stores event-specific parameters.
2. **Main calculation** (``calculate_envelopes``) — orchestrates the
   computation for nominal parameters and their variations.
3. **Damping-dependent branching** — ``_calculate_delta_p_for_damping``
   takes the overdamped or the underdamped solution according to the damping
   ratio :math:`\varepsilon` of the set of D and H.
4. **Analytical solution** — the ``_get_*damped_delta_p_base`` methods
   implement the closed-form solutions to the second-order ODEs.

The ``PhaseJumpTransferFunction`` calculator does not tell the two regimes
apart. It builds the transfer function of the converter, a virtual synchronous
machine whose PLL is a washout filter (time constant ``Tpll``) and whose angle
damping is the linear function ``KddSlope`` :math:`\cdot D +` ``KddOffset``,
and simulates its response to the phase step with ``scipy.signal.lsim``, for
the nominal :math:`H, D` and for two variations that move them in opposite
directions (:math:`H \cdot` ``RatioMin`` with :math:`D \cdot` ``RatioMax``,
and the reverse). The envelopes are the maximum and minimum of those
responses, of the nominal one scaled by ``1 + MarginHigh`` and by
``1 - MarginLow`` (the latter also delayed by ``MarginLowDelay``, to which the
EMT delay adds in EMT mode), and of an exponential bounding the decay of the
peaks of the scaled-up one, widened by the tunnel. They stop at the limits of
the unit, and the inner side at :math:`\pm(1 - tunnel)`.

The exponential starts at the largest peak of the scaled-up response. RTE's
reference notebook gives it the time constant that takes it to 5 % of that peak
when the line between two consecutive peaks crosses 5 %. That time jumps
whenever a peak is close to 5 %, and the envelope then moves between close
values of D: by 0.22 pu around D = 493 at SCR 10, for a jump of
:math:`0.3 \cdot (X_{eff} + X_{grid})`, and, timing instead when the response
itself falls below 5 % for good, by 0.26 pu around D = 1934 at SCR 2. As
agreed with RTE, DyCoV times the decay on the response, over the levels from
2.5 % to 10 % of the peak (``PHASE_JUMP_DECAY_LEVELS``, an octave either side of
5 %): the response falls below a level for good when the largest value it still
reaches drops below it, and the time constant is that of the exponential that
falls below those levels, on average, when the response does, so that the area
of the decay of the response between those levels equals the exponential's.
For a response that decays as an exponential it is that exponential, and it
changes smoothly with D. The decay is timed whole: the response is simulated on
the steps of the time vector until its slowest mode has fallen to
``PHASE_JUMP_DECAY_RESIDUE``, past the end of the vector if need be, so that the
envelopes do not depend on where the curves end. That simulation stops at
``PHASE_JUMP_DECAY_MAX_HORIZON_S`` after the jump, and a response that has not
fallen to 10 % by then, which only a converter that hardly damps it gives,
decays as the slowest mode of the converter.

On a time vector like the notebook's, which starts 1 s before the jump in steps
of 5 ms, DyCoV reproduces the responses of RTE's reference notebook, and its
envelopes but for that bound, which only narrows them during the decay of the
peaks: by up to 0.03 pu and 0.06 pu for D = 200 and D = 350 in the notebook's
examples.

As an example, the ``RoCoF`` calculator models a finite-duration frequency
ramp using the **superposition principle**: it computes the response to a
step-on ramp and subtracts the delayed response to a step-off ramp.

.. code-block:: python

   # rocof.py -> _calculate_delta_p_for_damping

   # 1. Response to the step-on ramp, shifted to the start of the event.
   p1, p_peak, t_response = calc_func(D, H, wn, epsilon, time_array - event_time)
   p1 = np.where(time_array < event_time, 0, p1)

   # 2. Response to the step-off ramp, shifted to the end of the ramp.
   p2, _, _ = calc_func(D, H, wn, epsilon, time_array - rocof_stop_time)
   p2 = np.where(time_array < rocof_stop_time, 0, p2)

   # 3. The final response is the superposition of both.
   delta_p = p1 - p2


Utilities
---------

``constants.py`` centralizes all "magic numbers" used throughout the module:
default simulation times, time constants, delays, and so on. When adding or
modifying a time-based parameter, always define it here rather than
hardcoding it in the calculator — this keeps the module consistent and makes
future tuning straightforward.