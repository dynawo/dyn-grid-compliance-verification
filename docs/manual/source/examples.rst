========
Examples
========

The best way to get a feel for DyCoV is to run one of the bundled examples.
They cover all three workflows and use real model files, so you can see exactly
what DyCoV produces before working with your own data.

All examples live under the ``examples/`` directory at the root of the
repository, except their curves, which are regenerated for each release and
published with it, so an installation brings them and a clone of the sources
does not. If you installed DyCoV natively on Linux, a copy was placed in
``$PWD/dycov/examples/`` (inside the directory the installer was run from).
If you are using the Docker or WSL image, the examples are copied to your home
directory the first time you start a session.


How the examples are organized
------------------------------

.. code-block:: text

   examples/
   ├── Model/
   │   ├── Wind/
   │   │   └── WECC4B/
   │   │       ├── Dynawo/
   │   │       │   ├── Zone1/
   │   │       │   └── Zone3/
   │   │       └── ReferenceCurves/
   │   └── ProducerCurves/
   │       ├── BESS/
   │       └── PPM/
   ├── Performance/
   │   ├── Single/
   │   │   └── WECC4B/
   │   │       └── Dynawo/
   │   └── ProducerCurves/
   │       ├── BESS/
   │       ├── PPM/
   │       └── SM/
   └── GFM/
       ├── Overdamped/
       ├── Underdamped/
       └── Fusion/

A few things worth noting about this layout:

* **Dynawo model examples** live alongside their reference curves
  (``ReferenceCurves/``) in the same case directory. For RMS model validation,
  the model is split into ``Zone1/`` and ``Zone3/`` subfolders, each with its
  own ``Producer.dyd``, ``Producer.par``, and ``Producer.ini``. The topology
  used on the producer side must match one of the
  :ref:`available topologies <topologies>`.

* **Producer curve examples** (``ProducerCurves/``) are a separate entity.
  A single set of curve files is shared across zones; the zone is identified
  through the PCS identifier in the filename and through a per-zone
  ``Producer.ini``.

* **Performance examples** use the ``Single/`` topology name, which refers to
  the producer-side electrical configuration (a single generating unit), not
  to a DyCoV-specific concept.

* **GFM examples** require only a ``Producer.ini`` — no network model and no
  Dynawo simulation involved.


RMS Model Validation
--------------------

This workflow validates that a dynamic model matches a reference behavior.
It always runs Zone 1 (unit-level) and Zone 3 (plant-level) independently.

Using a Dynawo model:

.. code-block:: console

   cd examples/Model/Wind/WECC4B
   dycov validate ReferenceCurves/ -m Dynawo/

Using producer curves instead of a Dynawo model. ``-c`` must point at the case
directory — the one containing ``Producer/`` and the per-zone
``Zone1/``/``Zone3/`` folders. Since the producer-curves example carries no
reference curves of its own, the reference here is borrowed from the WECC4B
example:

.. code-block:: console

   cd examples/Model
   dycov validate Wind/WECC4B/ReferenceCurves/ -c ProducerCurves/PPM/

In both cases, DyCoV compares the curves against the reference, evaluates
compliance, and writes a PDF report and interactive HTML plots under a
``Results/`` directory created next to the input passed to ``-m``/``-c`` —
here ``Wind/WECC4B/Results/`` and ``ProducerCurves/Results/`` respectively.
Use ``-o`` to choose a different location.


Electric Performance Verification
---------------------------------

This workflow checks compliance with grid-code dynamic performance
requirements. No reference curves are needed — only a producer response.

Using a Dynawo model:

.. code-block:: console

   cd examples/Performance/Single/WECC4B
   dycov performance -m Dynawo/

Using producer curves. ``-c`` must point at the case directory — the one
containing ``Producer/`` and ``Producer.ini``:

.. code-block:: console

   cd examples/Performance
   dycov performance -c ProducerCurves/PPM/

Results are likewise created next to the input — ``Single/WECC4B/Results/``
and ``ProducerCurves/Results/`` for these two examples — with the same PDF
and HTML structure.


Grid-Forming (GFM) Envelope Generation
--------------------------------------

Unlike the other two workflows, GFM analysis needs no Dynawo model — it
computes admissible dynamic response envelopes from the parameters of the unit.
All you need is a ``Producer.ini`` describing the GFM unit parameters.

.. code-block:: console

   cd examples/GFM/Overdamped
   dycov generate_gfm_envelopes -i Producer.ini

The three example configurations represent different dynamic regimes of the
closed-form responses:

* ``Overdamped/`` — a single damping (``Dmax = Dmin``) at which the unit's
  response is overdamped
* ``Underdamped/`` — a single damping at which the unit's response is
  underdamped
* ``Fusion/`` — a highest and a lowest damping (``Dmax`` and ``Dmin``) at
  which the response is overdamped and underdamped, whose envelopes are merged
  into a single one

Outputs are CSV files with the envelope data, static PNG figures,
interactive HTML plots and the ``results.json`` of each test, with a PDF
report of them all, written under ``Results/``. The three units are storage
units (``generator_type = BESS``), so their envelopes are those of the DTR
Fiche I18, which the revision 20260723 adds: the run needs ``current =
20260723`` in the ``[DTR]`` section of the configuration, and under an
earlier revision it stops, with no envelope to generate.