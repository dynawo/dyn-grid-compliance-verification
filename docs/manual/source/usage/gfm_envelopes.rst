=======================
GFM Envelope Generation
=======================

Overview
--------

Grid-Forming (GFM) analysis needs no Dynawo model and runs no Dynawo
simulation. Given the key parameters of a GFM unit, DyCoV computes its dynamic response, from
closed-form solutions or, for the phase jumps of ``PCS_RTE-IGFM1``, by
simulating its transfer function, and derives a set of *admissible response
envelopes*: upper and lower bounds on the dynamic response for specific grid
disturbances.

On its own, the result is not a pass/fail verdict but a quantitative envelope
that can be:

* examined visually to assess control robustness,
* compared against external requirements or certification criteria,
* reused across multiple engineering studies.

It runs in seconds and requires no Dynawo model.

They are also what the curves of a storage unit are checked against in its
performance verification, where ``dycov performance`` gives a verdict for every
test of the DTR Fiche I18 (see :ref:`Grid Forming tests in the performance
verification <gfm_performance>`). The envelopes this command writes can be
given to it, as the fiche has them sent to the producer.


.. _gfm_tests_by_unit:

Tests by kind of unit
---------------------

Which tests a unit is given follows from what it is, declared with
``generator_type`` in the ``[DEFAULT]`` section of its input file (see
:ref:`GFM Producer Input <gfm_producer_input>`):

* ``BESS`` — a non-synchronous storage unit, which the DTR Fiche I18
  "Grid Forming" covers when its installation is of type C or D (the
  performance verification checks the type; the envelope generation does not,
  and generates them for any storage unit). It is given the full matrix of the fiche as
  one PCS, ``PCS_RTE-I18z1``, whose scenarios are those of the four tests of
  the fiche. The fiche is one the revision 20260723 of the DTR adds, so its PCS
  lives in the delta of that revision
  (``templates/revisions/20260723/PCS/gfm/BESS``), and a run on an earlier
  revision (``current`` of ``[DTR]``) gives a storage unit no Grid Forming test:

  .. list-table::
     :header-rows: 1

     * - I18 test
       - Scenarios
       - Operating conditions
     * - Test 1, phase jump of the voltage at the infinite bus
       - ``S_VolAngStep1`` to ``12``
       - OC1 to OC5
     * - Test 2, amplitude step of the voltage at the infinite bus
       - ``S_VolAmpStep1`` to ``6``
       - OC1 to OC7
     * - Test 3, short-circuit ratio jump
       - ``S_SCRup1``, ``S_SCRdown1``
       - OC1 to OC5
     * - Test 4, frequency variation (RoCoF)
       - ``S_Rocof1`` to ``12``
       - OC1 to OC5

  The fiche asks for every test at OC2 and OC3, and at the other operating
  points only when they drive the unit into current limitation, which the tool
  cannot see in the parameters of a unit nor in its curves. As in the version
  Type C/D of the Fiche I16, the PCS runs OC1, OC4 and OC5, and OC6 and OC7 of
  test 2, only when ``run_OC1``, ``run_OC4``, ``run_OC5``, ``run_OC6`` or
  ``run_OC7`` is ``true`` in its ``[PCS_RTE-I18z1]`` section. They are empty as
  shipped, so the envelope generation and the performance verification leave
  those points out, and the log names them; set them to ``true`` in that
  section of ``config.ini``, or of a description of your own of the PCS, for
  the operating points at which the unit reaches current limitation. That is
  the producer's to declare, so the report does not count it as a departure
  from the norm.

  The scenarios of a test inherit its settings from the alias file next to
  the PCS (``PhaseJumpTest``, ``AmplitudeStepTest``, ``SCRJumpTest`` and
  ``RoCoFTest``). The fiche takes Pn, the rated active power of the PGU, as
  the base of all of it, which the INI file declares as ``Pnom``: the active
  power of the operating points is a fraction of it (``0.95*Pnom``), as is the
  power near its limits the envelopes hold the unit to (``PmaxMOISTunnel`` and
  ``PminMOISTunnel``), and the envelopes, the reactances and the short-circuit
  ratios are in pu of it. An operating point beyond the limits of the unit is
  warned of, since its envelopes are cut by them. The grid short-circuit ratios are those of the
  fiche: ``SCRmin = 2``, ``SCRmed = 10`` and ``SCRmax = 20`` (``[GFM]``
  section of the configuration). The events and the envelopes are drawn from
  the ideal converter of the fiche, whose effective reactance is 0.27 pu and
  whose inertia is TR = 10 s, an ``H`` of 5 s: the PCS declares both, so they
  are used whatever the input file says, and the events are those the fiche
  tabulates. RTE may set other values in
  the convention d'exploitation, which a description of the user for
  ``PCS_RTE-I18z1`` holds, in its ``Xeff`` and its ``H`` (see
  :ref:`GFM Producer Input <gfm_producer_input>`). Since the fiche fixes the
  inertia, the unit gives its damping as ``Dmax`` and ``Dmin``, or as the
  single ``D`` of earlier releases, and not as the set of each regime.
  Test 5, the faults, is for information only in the fiche: it has no
  envelope, and DyCoV does not generate it. The fiche applies
  at the PGU terminals, the Node 1 of the Zone 1 of the DTR, and so the PCS is
  one of Zone 1.

  The fiche links a set of example envelopes, which the repository keeps under
  ``docs/GFM_envelopes_curves/Envelopes``. For the unit its README describes,
  in EMT mode and with every optional operating point run, the PCS gives the
  same responses in all its tests, and the same envelopes in the phase jumps
  and the steps of the voltage, within the four significant digits of the
  files; a test of the tool checks it. The envelopes of the SCR jumps and of
  the RoCoF tests keep the settings of DyCoV, as agreed with RTE, which are not
  those of the set: a ``MarginLow`` of 0.5 where the set takes 0.3, the limits
  of the tunnel of the SCR jumps at ±0.95 Pn where it takes ±0.98, and the
  variations of D and H of the RoCoF tests at 0.8 and 1.2 where it takes 0.85
  and 1.15. Given those settings, the PCS gives the envelopes of the set too.

* ``PPM`` — a power park module, which the fiche does not cover. It keeps the
  four PCS built on the envelope method agreed with RTE before the fiche
  existed (``templates/PCS/gfm/PPM``).


Supported disturbance cases
---------------------------

DyCoV currently supports four predefined disturbance families:

* **Amplitude Step** — computes reactive current (:math:`I_q`) envelopes in
  response to a step change in the grid voltage amplitude.

* **Phase Jump** — computes active current (:math:`I_p`) envelopes in response
  to a sudden change in the grid voltage phase angle. This is typically the
  most critical disturbance for GFM units. In ``PCS_RTE-IGFM1`` the responses
  are those of the transfer function of the converter (a virtual synchronous
  machine whose PLL is a washout filter), as RTE now computes them, whatever
  the damping: overdamped and underdamped units are treated alike. A phase
  jump PCS of your own keeps the closed-form response of each regime unless
  its tests name ``calculator = PhaseJumpTransferFunction``. A copy of
  ``PCS_RTE-IGFM1`` that sets only some keys takes the others from the
  packaged one, its calculator and its ``RatioMin`` and ``RatioMax`` of 0.7
  and 1.3 included.

* **RoCoF** (Rate of Change of Frequency) — computes active power
  (:math:`P`) envelopes in response to a frequency ramp, active current
  (:math:`I_p`) ones for the DTR Fiche I18, whose PCS names that magnitude
  (``envelope_magnitude``). Finite-duration events are modeled by
  superimposing step responses.

* **SCR Jump** — computes active current (:math:`I_p`) envelopes following a
  sudden change in the Short-Circuit Ratio (grid impedance), differentiated
  between overdamped and underdamped responses.

In the RoCoF and the SCR Jump, each variation of D and H takes the response of
its own regime, overdamped or underdamped, so the variations of a unit close to
critical damping may fall on both sides of it and the envelopes take them all
into account.


Damping and inertia of the unit
-------------------------------

The ``[GFM Parameters]`` section of the input file gives the damping and the
inertia of the unit as RTE names them for every test: ``Dmax`` and ``Dmin``,
the highest and the lowest damping of the unit, and ``H``, its inertia. DyCoV:

1. Computes the envelopes of each of the two dampings, with that inertia.
2. Merges them into the widest band: the maximum of the upper limits and the
   minimum of the lower limits of both.

The merged envelopes cover the response of the unit at either damping. When
both are equal, the unit has a single damping and the envelopes are its own.

``Dmax``, ``Dmin`` and ``H`` go together: the command stops before generating
anything when the file gives one of them without the others. A PCS may fix
any of them for its tests, over the file, the most specific section that fixes
one prevailing; a ``D`` it fixes stands for ``Dmax`` and ``Dmin`` alike, unless
the same or a more specific section fixes them. Its tests stop when a value it
fixes is not a finite number, not below zero for a damping and above zero for
``H``; when it leaves ``Dmax`` below ``Dmin``; or when it fixes a key of the
other form: a key of the set of each regime below over a file that gives
``Dmax``, ``Dmin`` and ``H``, or ``D`` and ``H``, and the reverse.

When the file gives neither ``Dmax`` nor ``Dmin``, the keys of earlier releases
are still read, for this release only and with a warning: a single ``D`` with
``H``, which is ``Dmax = Dmin = D``, or the set of each regime of the
closed-form responses, ``D_Overdamped`` with ``H_Overdamped`` and
``D_Underdamped`` with ``H_Underdamped``, whose envelopes are merged in the same
way. Rename them to ``Dmax``, ``Dmin`` and ``H``.

For the input file format, see :ref:`GFM Producer Input <gfm_producer_input>`.


Basic usage
-----------

.. code-block:: console

   dycov generate_gfm_envelopes -i <path_to_input.ini>

By default, results are written to a ``Results/`` directory created next to
the input file (inside the directory that contains it). To specify a
different output directory, use ``-o``:

.. code-block:: console

   dycov generate_gfm_envelopes -i examples/GFM/Overdamped/Producer.ini -o gfm_results

The tool reads the parameters from the INI file, computes the envelopes for
all supported disturbance cases, and writes the results under the output
directory.

EMT mode
^^^^^^^^

By default, the generated envelopes are meant to be compared against RMS
simulations. Pass ``-e``/``--emt`` to generate envelopes for comparison
against EMT simulations instead:

.. code-block:: console

   dycov generate_gfm_envelopes -i examples/GFM/Overdamped/Producer.ini -e

In EMT mode, the envelopes and the PCC signal are shifted in time by the
``emt_delay`` value (in seconds) read from the ``[GFM Parameters]`` section of
the input file, to account for the initial response of an EMT simulation. The
delay defaults to 0.02 s when the key is absent; all the shipped examples
define it explicitly. Without EMT mode, ``emt_delay`` has no effect. During
the delay of a phase jump of ``PCS_RTE-IGFM1``, the envelopes span from the
initial active current to the values they start from once the delay is over,
so they hold both a unit that has not responded yet and one that already has.

A unit whose curves come from EMT simulations may declare it in its input file
instead, with ``emt = true`` in its ``[GFM Parameters]`` section: the
envelopes are then for EMT simulations without ``-e``, as they are when the
performance verification generates them.


.. _gfm_outputs:

Understanding the outputs
-------------------------

Results are organized hierarchically under ``Results/``:

.. code-block:: text

   Results/
   ├── Reports/
   │   └── report.pdf
   └── <PCS>/
       └── S_<Scenario>/
           └── OC<k>/
               ├── *.csv
               ├── *.png
               ├── *.html
               ├── *_ini_dump*.txt
               └── results.json

Where:

* ``<PCS>`` identifies the GFM PCS: ``PCS_RTE-I18z1`` for a storage unit,
  ``PCS_RTE-IGFM1`` to ``4`` for a power park module.
* ``S_<Scenario>`` identifies the disturbance scenario (e.g. Phase Jump,
  Amplitude Step, RoCoF, SCR Jump).
* ``OC<k>`` identifies a specific operating condition for that scenario.

The **PDF report** in ``Reports/`` gathers every test of the run. Its summary
lists them all, and each PCS has a section that describes its tests, with a
page per scenario and operating condition: the parameters of the test, the
envelope figure and a link to its HTML version. It is compiled with LaTeX, so
the packages listed in the installation instructions are needed, as for the
verification reports.

For each combination of PCS, scenario, and operating condition:

* **CSV file** — the numerical time series of the admissible envelopes (upper
  and lower bounds for the relevant signal: :math:`P`, :math:`I_p` or
  :math:`I_q`), and the response of the unit at ``Dmax`` (the ``PGU`` column).
  When the unit has two dampings and ``save_all_envelopes = true`` in the INI
  file, the CSV also includes the envelopes of each damping (``upper_Dmax``,
  ``lower_Dmax``, ``upper_Dmin`` and ``lower_Dmin``); the response at ``Dmin``
  is only in the figure.

* **PNG figure** — a static visualization of the envelopes (``Envelopes``)
  alongside the ideal response (``Ideal response``), the response of the unit at
  ``Dmax``. With two dampings it also draws the response at ``Dmin``, and the
  envelopes of each when they are saved, each named after its damping, and its
  parameters give both dampings. The legend names what each curve is: the
  magnitude is on the axis, and every curve is at Node 1, the PGU terminals,
  which is also where the parameters give the steps of the voltage and of its
  angle (``ΔV_Node1``, ``Δθ_Node1``).

* **HTML file** — an interactive version of the same figure (powered by
  Plotly), allowing zooming, panning, and detailed data inspection.

* **INI dump file** — the exact set of input parameters used for the
  calculation, including internally derived values such as the damping ratio
  :math:`\varepsilon`, one per damping when the unit has two
  (``*_ini_dump_Dmax.txt`` and ``*_ini_dump_Dmin.txt``). Intended for full
  traceability.

* **results.json** — what describes the envelopes: the magnitude they bound,
  whether they are for EMT simulations, the duration of the event and the
  parameters printed on the figure. The performance verification reads it
  back, with the CSV file, when it is given the envelopes.


Interpretation
--------------

The envelopes define the *admissible dynamic response bounds* for a given
disturbance and operating condition. A GFM unit whose response remains within
the envelope is considered compliant with the criteria of the test.

On its own, this command issues no pass/fail verdict: interpretation of the
envelopes is the responsibility of the user and depends on the applicable
regulatory or engineering framework. The verdict on the curves of a storage
unit is that of the criteria of the DTR Fiche I18, which its performance
verification applies.


.. _gfm_performance:

Grid Forming tests in the performance verification
--------------------------------------------------

The performance verification of a storage unit runs the tests of the DTR Fiche
I18 along with those of the other fiches, under ``PCS_RTE-I18z1``; a power park
module or a synchronous machine is not given them. Given the curves of the
producer (``dycov performance -c``), it checks those the producer delivers for
the tests. Given the Dynawo model of the installation (``-m``), it simulates the
tests on the model of the PGU, which the ``Zone1`` subdirectory of the model
holds, laid out as the Zone 1 of a model validation (its DYD, PAR and INI
files), next to the files of the installation; a model without it leaves the
tests out, and one with several PGU makes them invalid. Each test is simulated
on the grid of the version Type C/D of the Fiche I16, whose Zone 1 runs the same
events, with the values of the test the envelopes are drawn from: its operating
point, its short-circuit ratio and its event, all in the base of ``Pnom``, as
the PCS, or a description of the user of ``PCS_RTE-I18z1``, defines them, so
the ``[GFM Parameters]`` section is needed even when the envelopes are given
with ``-g``; a description of the user of that Zone 1 plays no part. The
currents at the PGU terminals, in pu of ``Pnom`` too, are checked as delivered
curves are, and the simulation lasts until the envelopes end, a minute at the
least. A test that
Dynawo cannot simulate is reported as a failed simulation, and the jumps of the
short-circuit ratio are not applicable at OC1, which that Zone 1 does not run:
at no power the jump moves no current. As in that Zone 1, the grid ramps to its
initial frequency before a RoCoF test, so a unit with a frequency droop starts
the test away from its operating point, outside its envelope, and fails it.
With ``--curves-only`` the simulated tests are not checked. Otherwise the
curves, delivered or simulated, are checked against the envelopes of the test,
which are:

* read from the directory given with ``-g``/``--gfm-envelopes``, the output of
  ``dycov generate_gfm_envelopes`` for the producer. It holds a subdirectory
  per producer, named after it, or else it is the output of a single run,
  which then serves every producer:

  .. code-block:: console

     dycov generate_gfm_envelopes -i ProducerCurves/Producer.ini -o Envelopes
     dycov performance -c ProducerCurves -g Envelopes

* or else generated from the ``[GFM Parameters]`` section of the INI file of
  the producer (see :ref:`GFM Producer Input <gfm_producer_input>`), the same
  section an envelope generation reads, so that one INI file serves both
  commands. The envelopes are for RMS simulations unless the section declares
  ``emt = true``.

The fiche tests a single converter, the PGU, while the ``[DEFAULT]`` section
of the INI file of a performance verification describes the whole
installation, which the other fiches test at the PDR. The ``[GFM Parameters]``
section therefore describes the PGU: its ``Pnom`` and, when they differ from
those of ``[DEFAULT]``, its ``p_max_injection``, ``p_max_consumption``,
``q_max`` and ``q_min``, which give the operating points of the tests and the
limits the envelopes are bounded by (``q_max`` bounds the reactive current in
both directions). The
installation decides whether the fiche applies: the DTR applies it to the
storage installations of types C and D, the category the connection voltage
and the maximum power at injection of ``[DEFAULT]`` give, and only under the
revision of the DTR that adds it, 20260723. A producer that declares no
``[GFM Parameters]``, and whose envelopes are not given, has its Grid Forming
tests reported as missing the envelopes. With ``-p PCS_RTE-I18z1``, the run
checks the Grid Forming tests alone. Only the operating points the PCS runs
need curves: OC2 and OC3, and the optional points (OC1 and OC4 to OC7) that
``run_OC<n>`` asks for (see above); the curves of the others are not read.

The curves are those of the producer (``ProducerCurves/<producer>/``), laid
out as any other set of curves given to DyCoV: a ``CurvesFiles.ini`` and, for
every test, a curve file named after the test
(``PCS_RTE-I18z1.S_VolAngStep1.OC2.csv``, or a COMTRADE or EUROSTAG file) with
its ``.dict``. The fiche asks for the RMS active and reactive currents and the
voltage at the PGU terminals, sampled every 1 ms at most and covering at least
from the event to the steady state. Curves that stop before the end of the
envelope show the steady state when the unit has stayed inside the final band
of the envelope, within ``envelope_tolerance``, over their last
``steady_state_duration`` (1 s, ``[GFM]`` section), after the event; they are
then checked over the time they cover. A test whose curves miss one of them,
or stop before that, is reported as missing producer curves. They are the Node 1 of the Zone 1 of the
DTR, so the dictionary may name them after that bus, or after the connection
point as the other performance curves do:

.. code-block:: ini
   :caption: CurvesFiles.ini

   [Curves-Dictionary]
   time = time

   [Curves-Dictionary-Zone1]
   InternalNode1_BUS_ActiveCurrent = Ip
   InternalNode1_BUS_ReactiveCurrent = Iq
   InternalNode1_BUS_Voltage = U

   [Curves-Dictionary-Zone3]

The ``.dict`` of each test declares in its ``[Curves-Metadata]`` section the
time of the event in the curves, ``sim_t_event_start``, which DyCoV aligns
with the event of the envelopes. The currents are in pu of the ``Pnom`` of the
PGU.

A test is **compliant** when:

* the current the envelope bounds (:math:`I_p` or :math:`I_q`) stays inside
  it, over the time both cover, within ``envelope_tolerance`` (0.005 pu, which
  also absorbs the narrowing of the envelopes in their first 20 ms). The
  curves are checked unfiltered: the Fiche I18 sets no filter;
* no oscillation of the active or reactive current between ``damping_f_min``
  and ``damping_f_max`` (0.1 Hz and 10 Hz) is damped less than
  ``thr_damping_ratio`` (40 %). The damping is estimated with the Matrix
  Pencil method the fiche names for checking the compliance: the curve, from
  ``damping_event_delay`` (5 ms) after each discontinuity of the event to the
  end of the envelope or of the curve (during the frequency ramp and after it,
  for the RoCoF tests), is sampled every ``damping_time_step`` (5 ms) and
  fitted with the poles of the modes it holds. The pencil parameter is a third
  of the samples, and the poles are those of the largest singular values of
  the pencil, down to the last one above ``damping_rank_tolerance`` (1e-4)
  times the largest that is ``damping_rank_gap`` (10) times the next one, and
  past it while the next drop is steeper, so that the two singular values of
  an oscillation that spans less than a period of the window are not cut
  apart. A sum of damped exponentials under noise or rounding has that gap
  between its modes and the noise, so neither gives a pole; a curve that is
  not one, such as one that ramps up to a current limit, has none, and gives
  no pole for its kink. RTE's implementation fits six poles, whatever the curve holds, which
  leaves the noise or the rounding of the values to decide the poles the curve
  does not need. The fiche judges every oscillation
  present in the curve, so a mode of the band counts unless its window does
  not hold half of its period (the fit follows a trend of the curve with it,
  such as the response to a ramp of the frequency), or its amplitude is below
  ``damping_min_amplitude`` (0.001 pu), the numerical noise of the curve.

The last criterion of the fiche, that the converter stays connected and
stable, is not checked apart: a curve that leaves the envelopes or oscillates
fails the test, but the envelopes of the operating point at no power, OC1,
admit a zero current over part of the test or all of it, which a tripped
converter would also give. A test
whose curves miss one of
the currents or the voltage, or stop before they show the steady state, is
reported as missing producer curves; one whose curves cannot be read is an
invalid test.

Every test is in the summary of the report, and the tests whose curves were
judged have a page in the section of the PCS: the parameters of the test, the
figure of the envelopes with the curve, named ``Provided curve`` when the
producer delivers it and ``Simulated`` when it is simulated on the model, and
the envelope and damping checks with their verdict. The figure of a simulated
test also draws the
simulated curve before the event, over the share of the time it shows after
the event that ``graph_preevent_trange_pct`` of ``[Figures]`` gives, as the
figures of the other tests do. The envelopes and the response of the ideal
source start where the figure started them before, and the checks, the CSV file
and ``results.json`` cover the time of the envelopes alone. The results of each test are under
``Results/<producer>/PCS_RTE-I18z1/S_<Scenario>/OC<k>/``, as for the envelope
generation, and its ``results.json`` adds the compliance, how far the curve
leaves the envelope and over which time they are compared, and every
oscillating mode that counts (curve, window, frequency, damping ratio and
amplitude, in pu).

.. note::
   The Matrix Pencil method fits the response with a sum of damped
   exponentials, as many as the modes the curve holds. Every mode that counts
   is listed, with its amplitude, in the ``results.json`` of the test. An
   oscillation of 1 Hz with a damping of 5 %, added to the ideal response of
   the 64 tests of a unit at OC2 and OC3 under white noise of 1e-4 pu, is
   found in 62 of them when it is of 0.05 pu or of 0.01 pu, with a damping
   estimated between 2 % and 11 %; RTE's six poles find it in none of them.
   Without an oscillation no test fails, nor does one whose unit responds as
   with D 20 % lower or higher, or one whose current is clipped at a limit.
   Near the threshold the estimate spreads: a mode of 0.05 pu at 1 Hz damped
   45 % fails 7 of the 64 tests, and one damped 35 % fails 53. In the 0.5 s of
   the fast frequency ramps, a well-damped mode that spans less than a period
   cannot always be told from the trend under noise or the rounding of the
   values: on a rise with one mode damped 45 % to 70 %, about 5 % of such
   curves fail. A kink hides the oscillations on it: on a curve that ramps up
   to a current limit, or is clipped at it, the singular values show no gap
   and the fit may keep no pole in the band, so the oscillation above is found
   in only 16 of the 64 tests when their current is clipped at 70 % of its
   excursion. A test whose damping check finds no oscillation has not been
   shown to have none.