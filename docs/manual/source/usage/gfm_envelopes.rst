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

The result is not a pass/fail verdict but a quantitative envelope that can be:

* examined visually to assess control robustness,
* compared against external requirements or certification criteria,
* reused across multiple engineering studies.

It runs in seconds and requires no Dynawo model.


Supported disturbance cases
---------------------------

DyCoV currently supports four predefined disturbance families:

* **Amplitude Step** — computes reactive current (:math:`I_q`) and reactive
  power envelopes in response to a step change in the grid voltage amplitude.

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

* **RoCoF** (Rate of Change of Frequency) — computes active power envelopes
  in response to a frequency ramp. Finite-duration events are modeled by
  superimposing step responses.

* **SCR Jump** — computes stability and power response envelopes following a
  sudden change in the Short-Circuit Ratio (grid impedance), differentiated
  between overdamped and underdamped responses.

In the RoCoF and the SCR Jump, each variation of D and H takes the response of
its own regime, overdamped or underdamped, so the variations of a unit close to
critical damping may fall on both sides of it and the envelopes take them all
into account.


Standard mode vs. Hybrid mode
-----------------------------

DyCoV automatically detects the operating mode from the parameters defined in
the ``[GFM Parameters]`` section of the input file.

**Standard mode** uses a single set of damping and inertia constants (``D``
and ``H``) to compute one pair of upper and lower envelopes.

**Hybrid mode** is activated when both overdamped and underdamped parameter
sets are provided (``D_Overdamped``, ``H_Overdamped``, ``D_Underdamped``,
``H_Underdamped``). In this case DyCoV:

1. Computes independent envelopes for each damping regime.
2. Constructs a **merged envelope** by taking the maximum of the upper limits
   and the minimum of the lower limits across both cases.

The merged envelope provides a robust validation range that covers both dynamic
regimes simultaneously. For Hybrid mode, an INI dump file is also generated
for full traceability (see :ref:`GFM outputs <gfm_outputs>` below).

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
define it explicitly. Without ``-e``, ``emt_delay`` has no effect. During the
delay of a phase jump of ``PCS_RTE-IGFM1``, the envelopes span from the
initial active current to the values they start from once the delay is over,
so they hold both a unit that has not responded yet and one that already has.


.. _gfm_outputs:

Understanding the outputs
-------------------------

Results are organized hierarchically under ``Results/``:

.. code-block:: text

   Results/
   └── PCS_RTE-IGFMx/
       └── S_<Scenario>/
           └── OC<k>/
               ├── *.csv
               ├── *.png
               ├── *.html
               └── *_ini_dump.txt   (Hybrid mode only)

Where:

* ``PCS_RTE-IGFMx`` identifies the GFM PCS family.
* ``S_<Scenario>`` identifies the disturbance scenario (e.g. Phase Jump,
  Amplitude Step, RoCoF, SCR Jump).
* ``OC<k>`` identifies a specific operating condition for that scenario.

For each combination of PCS, scenario, and operating condition:

* **CSV file** — the numerical time series of the admissible envelopes (upper
  and lower bounds for the relevant signal: :math:`P`, :math:`Q`, or
  :math:`I_q`). When ``save_all_envelopes = true`` in the INI file, the CSV
  also includes the individual overdamped and underdamped traces.

* **PNG figure** — a static visualization of the envelopes alongside the PCC
  signal. In Hybrid mode, the individual over/underdamped traces can also be
  shown.

* **HTML file** — an interactive version of the same figure (powered by
  Plotly), allowing zooming, panning, and detailed data inspection.

* **INI dump file** (Hybrid mode only) — the exact set of input parameters
  used for the calculation, including internally derived values such as the
  damping ratio :math:`\varepsilon`. Intended for full traceability when hybrid
  configurations are used.


Interpretation
--------------

The envelopes define the *admissible dynamic response bounds* for a given
disturbance and operating condition. A GFM unit whose response remains within
the envelope is considered compliant with the criteria of the test.

DyCoV does not issue a pass/fail verdict for GFM analysis. Interpretation of
the envelopes is the responsibility of the user and depends on the applicable
regulatory or engineering framework.