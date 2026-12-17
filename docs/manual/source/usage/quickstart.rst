===============
Getting Started
===============

DyCoV has three main workflows, each with its own entry point:

* For :ref:`RMS Model Validation <model_validation>`: ``dycov validate``
* For :ref:`Electric Performance Verification <perf_verification>`: ``dycov performance``
* For :ref:`Grid-Forming envelope generation <gfm_envelopes_cmd>`: ``dycov generate_gfm_envelopes``

There are also two utility commands: ``dycov excel2inputs`` to write the input
files from the workbook that describes the installation, and ``dycov
anonymize`` to produce anonymized curve files. All commands are described
below.

Every command validates against a revision of the DTR, which the configuration
names and which has no default: set ``current`` in the ``[DTR]`` section of
``~/.config/dycov/config.ini`` (see :ref:`configuration`). The curves of the
examples follow ``20260723``. A run that finds none stops and lists the
revisions the tool implements.

Run ``dycov --help`` (or ``-h``) at any time to get a quick overview:

.. include:: helps/dycov.rst


.. _model_validation:

RMS Model Validation
--------------------

RMS model validation checks whether a dynamic model behaves as expected by
comparing its response against a set of reference curves. The tests follow the
*PCS* defined in the ION stage of the RTE DTR, but the objective here is to
validate the model — not the electrical performance of the installation. This
means reference curves are always required, in addition to either a Dynawo
model or producer curves.

You would use the command ``dycov validate``:

.. include:: helps/validate.rst

.. note::
   If you installed DyCoV natively on Linux, make sure the virtual
   environment is active before running any command:

   .. code-block:: console

      source $PWD/dycov/activate_dycov

   You can tell the environment is active because the shell prompt will show
   its name. The Docker and WSL installations handle this automatically.


.. _perf_verification:

Electric Performance Verification
---------------------------------

Electric performance verification checks whether an installation meets the
dynamic performance requirements defined in the RTE DTR PCS. Unlike model
validation, no reference curves are needed — the tool evaluates the producer
response directly against the PCS criteria.

This workflow applies to Power Park Modules (PPM), Battery Energy Storage
Systems (BESS), and Synchronous Machines (SM).

The producer response can come from a Dynawo model (the tool runs the
simulations) or from producer-provided curves. You would use the command
``dycov performance``:

.. include:: helps/performance.rst

Given the curves of a storage, or its model with that of its PGU in a
``Zone1`` subdirectory, it also checks the Grid Forming tests of the DTR Fiche
I18: their curves, delivered or simulated on the PGU, are checked against
envelopes, read from the output of ``dycov generate_gfm_envelopes`` given with
``-g`` or else generated from the INI file of the producer (see :ref:`Grid
Forming tests in the performance verification <gfm_performance>`).

.. note::
   If you installed DyCoV natively on Linux, make sure the virtual
   environment is active before running any command:

   .. code-block:: console

      source $PWD/dycov/activate_dycov

For the format of DYD and PAR files (the Dynawo model of the producer's
facilities), refer to the Dynawo documentation. The format of INI and curve
files is documented in this manual.


.. _gfm_envelopes_cmd:

GFM Envelope Generation
-----------------------

Grid-Forming (GFM) analysis needs no Dynawo model — no Dynawo simulation is
run. Given the key parameters of a GFM unit (inertia,
damping, effective reactance), the tool computes the admissible upper and
lower response envelopes for specific grid disturbances: the tests of the DTR
Fiche I18 for a storage unit, those agreed before it for a power park module.

You would use the command ``dycov generate_gfm_envelopes``:

.. include:: helps/generate_gfm_envelopes.rst

The output consists of CSV files with the envelope data, static PNG figures,
interactive HTML plots, and a PDF report that gathers every test. The
performance verification of a storage unit checks its curves against these
envelopes, and gives the verdict of each test.

.. seealso::
   For a detailed description of the supported disturbance cases, input
   parameters, and output format, see :doc:`GFM Envelope Generation <gfm_envelopes>`.


Generate Producer Input Files
-----------------------------

If you have the workbook describing the installation, ``dycov excel2inputs``
writes every input file from it in one step — both zones and the
reference-curve tree:

.. include:: helps/excel2inputs.rst


Curve Anonymizer
----------------

The anonymizer produces a version of your curves with generic signal names
and an added noise signal, useful for sharing data without exposing
proprietary information. It also removes the oscillation a simulation adds to
its own curves, which a reference curve should not carry: only a sustained
one, swinging fast with swings of a similar size for at least 0.2 s, so the
response to an event, which dies out, is left as it is, and so is the signal
wherever it does not oscillate. It then reduces the curves to the samples
that carry their shape, keeping a floor of samples in the event window. Each of
those is asked not to run by giving it a zero: ``--deripple 0`` keeps the
oscillation, ``--compression 0`` keeps every sample, ``--noisestd 0`` adds no
noise. The output directory receives one folder per producer of the curves it
is given, if they have one, each with a dictionary per curve and its index
``CurvesFiles.ini``, which names only the files anonymized and none of the
columns of the producer's files; the curves given are left as they are. A
curves file the index names for a test of another name keeps the dictionary of
that test, as a workbook writes it. You would use the command
``dycov anonymize``:

.. include:: helps/anonymize.rst