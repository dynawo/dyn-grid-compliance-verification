======
Inputs
======


Overview
--------

The inputs to DyCoV depend on the workflow you are running, but in all cases
the goal is the same: describe the producer's installation to the tool so it
can run the appropriate tests and compare the results against the applicable
criteria.

For **simulation-based workflows**, the core inputs are three files that
describe the Dynawo model on the producer's side — everything to the "left"
of the connection point (the PDR bus):

* **DYD** — defines the equipment and connectivity of the producer's network,
* **PAR** — contains the parameter values for each piece of equipment,
* **INI** — provides additional metadata that cannot be expressed in DYD/PAR
  files (nominal values, operating limits, topology, etc.).

It is also possible to skip the Dynawo model entirely and provide a set of
**producer curves** directly (see :ref:`Producer Curves <producerCurves>`
below). In this case DyCoV evaluates the PCS criteria on the provided curves
without running any simulation.

For **RMS Model Validation**, a set of **reference curves** is always required
in addition to the model or producer curves (see
:ref:`Reference Curves <referenceCurves>` below). These are the baseline
against which the model's response is compared.

See the ``examples/`` directory at the top level of the repository for
ready-to-run cases illustrating each input organization.


Producer Model
--------------

The *Producer Model* is built from three files: **DYD**, **PAR**, and **INI**.

The **DYD** file expresses the models and connectivity of the producer's
installation — everything to the left of the PDR bus. This bus should *not*
be defined in the producer's DYD, since it is already defined internally by
DyCoV to represent the grid connection point. The producer model should only
express the connections between the PDR bus and the production plant equipment.

The **PAR** file contains the parameter values for all equipment defined in
the DYD.

The **INI** file provides the additional information that DyCoV needs but
that cannot be derived from DYD/PAR files: nominal voltage, active and
reactive power limits, topology identifier, and so on.

For **Electric Performance Verification**, the three model files should all
live in the same directory, which is then passed to ``dycov performance``
via the ``-m`` option. The three files share their name, and the INI is read
under the name ``Producer.ini``, so they are ``Producer.dyd``, ``Producer.par``
and ``Producer.ini``.

For **RMS Model Validation**, the directory must contain two subdirectories
named ``Zone1/`` and ``Zone3/``, each with its own set of three files.
Zone 1 should represent a single production unit (e.g. a single wind turbine),
while Zone 3 should represent the complete installation at the PDR, including
plant-level control. For the precise definition of these zones, refer to
PCS I16 in the RTE DTR. The ``Zone1/`` model is what the PCS of zone 1
(``PCS_RTE-I16z1``) validate: a run limited with ``-p`` to a PCS of zone 3
(``PCS_RTE-I16z3``, or the tests declared for ``PCS_RTE-F16z3``) accepts a
directory with ``Zone3/`` alone.

The INI file of ``Zone3/`` describes the complete installation, so its
connection voltage and its maximum power at injection give the installation
the category, A to D, the DTR defines. From the revision of the DTR of
20260723, a storage installation of type C or D is validated against another
version of the Fiche I16 (see :ref:`PCS I16 <pcs-i16-types>`), and the category
is all the tool needs to choose it: nothing is declared for it.

The version for types C and D simulates the tests of the Fiche I18 in Zone 1,
whose phase jumps and voltage steps are sized by the effective reactance of the
ideal converter of that fiche, 0.27 pu of the nominal apparent power of the
unit, which the PCS fixes: the INI file of ``Zone1/`` declares nothing for it,
and only a description of the user may change it.

.. note::
   The name *PDR* always refers to the real connection point of the complete
   installation to RTE's grid. The connection node of the Zone 1 unit model is
   an internal node of the aggregated plant model, named **InternalNode1** in
   DyCoV outputs (reports, figures, and curve signal names such as
   ``InternalNode1_BUS_Voltage``) — it corresponds to the node called *Node1*
   in the DTR. In the DYD/PAR files the connection bus keeps its internal id
   ``BusPDR`` for both zones, and reference-curve dictionaries for Zone 1
   accept both namings. The converter-output node of the Zone 1 unit model,
   between the unit and its transformer, is named **InternalNode2** (the node
   called *Node2* in the DTR); the signals named after it
   (``*_GEN_ActiveCurrentNode2``, ``*_GEN_ReactiveCurrentNode2``,
   ``*_GEN_VoltageNode2``)
   are measured there. A Zone 1 reference-curve dictionary declares eight
   signals: those three, ``InternalNode1_BUS_Voltage`` (or its
   ``BusPDR_BUS_Voltage`` alias), the active and reactive power at the
   node the converter controls,
   ``*_GEN_ActivePowerControlledNode`` and ``*_GEN_ReactivePowerControlledNode``,
   and those at InternalNode1, ``InternalNode1_BUS_ActivePower`` and
   ``InternalNode1_BUS_ReactivePower``, which the report draws without
   comparing them.
   Dictionaries written before these signals were named after the nodes —
   ``InjTerminal`` for ``Node2``, ``ControlledPu`` for ``ControlledNode`` — are
   still accepted.
   It may also declare the setpoints sent to the converter,
   ``*_GEN_ActivePowerSetpointPu``, ``*_GEN_ReactivePowerSetpointPu`` and
   ``*_GEN_VoltageSetpointPu``, which are not compared: in a setpoint step,
   the report draws the one the step moves over the magnitude it drives.

For information on the DYD and PAR file formats, refer to the
`Dynawo documentation <https://dynawo.github.io/>`_.


.. _gfm_producer_input:

GFM Producer Input (.ini file)
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

The ``dycov generate_gfm_envelopes`` command takes a dedicated ``.ini`` file that
describes the Grid-Forming unit. It must contain a ``[DEFAULT]`` section for
nominal and operational parameters, and a ``[GFM Parameters]`` section for
the core GFM control constants. The INI file of a producer of a performance
verification can be that file: given the same ``[GFM Parameters]``, the
performance verification of a storage generates the envelopes of the producer
from it (see :ref:`Grid Forming tests in the performance verification
<gfm_performance>`). Its maximum consumption, ``p_max_consumption``, then gives
the lowest active power of the unit, which the INI file of an envelope
generation declares as a negative ``p_min_injection``.

The ``generator_type`` of the ``[DEFAULT]`` section, ``BESS`` or ``PPM``, says
what the unit is, and with it which tests it is given: a storage unit gets
the matrix of the DTR Fiche I18, a power park module the tests agreed with RTE
before the fiche (see :ref:`Tests by kind of unit <gfm_tests_by_unit>`). The
command stops when it is missing.

A typical file looks like this:

.. code-block:: ini
   :caption: Example GFM Producer INI file

   [DEFAULT]
   # Kind of unit: BESS or PPM
   generator_type = BESS
   # Nominal voltage at the PDR bus (in kV)
   # Allowed values: 400, 225, 150, 90, 63 (land) and 132, 66 (offshore)
   u_nom = 225
   # Active power limits (in MW), the consumption of a storage unit as a
   # negative minimum injection
   p_max_injection = 100.0
   p_min_injection = -100.0
   # Reactive power limits (in MVar)
   q_max = 50.0
   q_min = -50.0

   [GFM Parameters]
   # Highest and lowest damping constant of the unit, equal for a single one
   Dmax = 250.0
   Dmin = 80.0
   # Inertia constant (in seconds)
   H = 5.0
   # Effective reactance from the inverter to the PGU terminals (in pu of Pnom)
   Xeff = 0.15
   # Rated active power of the PGU (in MW), the Pn of the DTR Fiche I18: the
   # base of every value in pu, of which the operating points are fractions
   Pnom = 110.0
   # Optional: the limits of the PGU, when [DEFAULT] describes the whole
   # installation, as in a performance verification (in MW and MVAr)
   p_max_injection = 100.0
   q_max = 50.0
   q_min = -50.0
   # Optional: short-duration maximum current (in pu of Pnom), which the
   # DTR Fiche I18 asks the manufacturer to define and bounds every envelope by
   Imax = 1.2
   # Optional: the curves of the unit come from EMT simulations, so its
   # envelopes are for them (false when absent)
   emt = false

The DTR Fiche I18 fixes the effective reactance, 0.27 pu, and the inertia,
TR = 10 s (an ``H`` of 5 s), of the ideal converter its envelopes are drawn
from, which RTE may change in the convention d'exploitation: its PCS declares
them, so the events and the envelopes of the fiche use them whatever the file
says, and the ``Xeff`` of the file serves only the PCS that fix none, those of a
power park module. A description of the user
for ``PCS_RTE-I18z1`` holds the values RTE sets otherwise: ``Xeff`` and the
inertia ``H``, the two keys the PCS declares. Since the fiche fixes the
inertia, a storage unit gives its damping as ``Dmax`` and ``Dmin``, or as the
single ``D`` of earlier releases: the tests of the fiche stop for a file that
gives the set of each regime of earlier releases instead.

The envelopes of both dampings are merged into the widest band, and
``save_all_envelopes = True`` keeps the envelopes of each in the CSV output
alongside the merged ones. The keys of earlier releases (``D`` with ``H``, or
``D_Overdamped``, ``H_Overdamped``, ``D_Underdamped`` and ``H_Underdamped``) are
still read for this release, with a warning, when the file gives neither
``Dmax`` nor ``Dmin``; rename them to ``Dmax``, ``Dmin`` and ``H``.

The command checks these constants before generating anything: every ``H``,
``Xeff`` and ``Pnom`` must be a finite number above zero, every ``D`` a finite
number not below zero, and ``Dmax`` not below ``Dmin``; and the file must give
``Dmax``, ``Dmin`` and ``H`` together, or else the former keys of a complete
set. Otherwise it stops and names each value that fails.

.. seealso::
   :ref:`GFM Envelope Generation <gfm_envelopes_cmd>` for a description of
   supported disturbance cases and output format.


Supported Dynamic Models
^^^^^^^^^^^^^^^^^^^^^^^^

Dynawo supports a wide variety of equipment models, and parameter names vary
across models even when they refer to the same physical quantity. For example,
the voltage regulation setpoint of a generating unit is called
``voltageRegulator_UsRefPu`` for synchronous generators,
``WTG4B_wecc_repc_URefPu`` for WECC wind models, and ``WPP_xWPRefPu`` for
IEC models. DyCoV maintains an internal dictionary that maps all these
variant names to a common identifier (``VoltageSetpointPu`` in this example).

This translation is transparent to the user, but it means that **supporting a
new or updated Dynawo model requires updating this internal dictionary**. See
the Developer Manual for details.

Currently supported models:

* Bus:
    * InfiniteBus
        Bus whose voltage magnitude and angle remains constant throughout the simulation
    * InfiniteBusFromTable
        Infinite bus with UPu, UPhase and omegaRefPu given by tables as functions of time
    * Bus
        Default bus model (just an electric node)
* Synchronous generators:
    * GeneratorSynchronousFourWindingsGoverPropVRPropInt
        Machine with four windings, a proportional governor on mechanical power and a
        proportional integral excitation voltage regulator
    * GeneratorSynchronousFourWindingsProportionalRegulations
        Machine with four windings, a proportional governor on mechanical power and a
        proportional excitation voltage regulator
    * GeneratorSynchronousFourWindingsTGov1Sexs
        Machine with four windings and standard IEEE regulations - TGov1, SEXS
    * GeneratorSynchronousFourWindingsTGov1SexsPss2a
        Machine with four windings and standard IEEE regulations - TGov1, SEXS and PSS2A
    * GeneratorSynchronousFourWindingsVRKundur
        Machine with four windings, fixed mechanical power and a Kundur proportional voltage
        regulator with no power system stabilizer
    * GeneratorSynchronousFourWindingsVRKundurPssKundur
        Machine with four windings, fixed mechanical power and a Kundur proportional voltage
        regulator with a power system stabilizer
    * GeneratorSynchronousThreeWindingsGoverPropVRPropInt
        Machine with three windings, a proportional governor on mechanical power and a
        proportional integral excitation voltage regulator
    * GeneratorSynchronousThreeWindingsProportionalRegulations
        Machine with three windings, a proportional governor on mechanical power and a
        proportional excitation voltage regulator
    * GeneratorSynchronousThreeWindingsDTRI8
        Ad-hoc machine model for the I8 PCS
* WECC Wind models:
    * WTG4AWeccCurrentSource
        WECC Wind Turbine model with a simplified drive train model (dual-mass model) and with a
        current source as interface with the grid
    * WTG4BWeccCurrentSource
        WECC Wind Turbine model with a current source as interface with the grid
    * WT4AWeccCurrentSource
        WECC Wind Turbine model with a simplified drive train model (dual-mass model), without the
        plant controller and with a current source as interface with the grid
    * WT4BWeccCurrentSource
        WECC Wind Turbine model without the plant controller and with a current source as interface
        with the grid
* IEC Wind models:
    * IECWPP4ACurrentSource2015
        Wind Power Plant Type 4A model from IEC 61400-27-1:2015
    * IECWPP4BCurrentSource2015
        Wind Power Plant Type 4B model from IEC 61400-27-1:2015
    * IECWPP4ACurrentSource2020
        Wind Power Plant Type 4A model from IEC 61400-27-1:2020
    * IECWPP4BCurrentSource2020
        Wind Power Plant Type 4B model from IEC 61400-27-1:2020
    * IECWT4ACurrentSource2015
        Wind Turbine Type 4A model from IEC 61400-27-1:2015
    * IECWT4BCurrentSource2015
        Wind Turbine Type 4B model from IEC 61400-27-1:2015
    * IECWT4ACurrentSource2020
        Wind Turbine Type 4A model from IEC 61400-27-1:2020
    * IECWT4BCurrentSource2020
        Wind Turbine Type 4B model from IEC 61400-27-1:2020
* WECC Storage models:
    * BESSWeccCurrentSource
        WECC Storage model
    * BESSWeccCurrentSourceNoPlantControl
        WECC Storage model without the plant controller
* Grid Forming storage models:
    * GridFormingConverterDroopControl
        Grid Forming converter with a droop control
    * GridFormingEpri
        EPRI Grid Forming converter model
* Lines:
    * Line
        AC power line - PI model
* Loads:
    * LoadAlphaBeta
        Load with voltage-dependent active and reactive power (alpha-beta model)
    * LoadPQ
        Load with constant reactive/active power
* Transformers:
    * TransformerFixedRatio
        Two winding transformer with a fixed ratio
    * TransformerRatioTapChanger
        Two winding transformer with a fixed phase and variable ratio


.. _referenceCurves:

Reference Curves
----------------

RMS Model Validation always requires reference curves — the baseline dynamic
behavior against which the model's response is evaluated. These are typically
obtained from field measurements or EMT simulations, though RMS curves from a
phasor simulation tool are also accepted.

The reference curves directory follows this structure:

.. figure:: figs_inputs/reference_curves.png
    :scale: 90

    Reference curves structure

Each test case (Operating Condition) requires a curve file and an associated
DICT file. The example above shows a PCS with two Benchmarks: Benchmark1 has
two Operating Conditions and Benchmark2 has one.

Each unit directory holds an index, ``CurvesFiles.ini``, that names the curve
file of each test. When a unit has none, DyCoV writes one from the model in
every unit directory that lacks it, listing the tests with no file, and stops
so that you name the file of each test you deliver. An index left as it was
generated stops every run until it names at least one file. The indexes and
the records already in the directory are left as they are.

Accepted curve file formats:

* **COMTRADE** — all versions up to C37.111-2013 are accepted, either as a
  single CFF file or as a DAT+CFG pair (both files must share the same name).
  When both forms are supplied, DyCoV reads the DAT+CFG pair and ignores the
  CFF file.
* **EUROSTAG** — only the EXP ASCII format is supported.
* **CSV** — the column separator must be ``";"``. A ``time`` column is
  required but does not need to be the first column.

Regardless of the format, **a companion DICT file is always mandatory**. It
has the same filename as the curve file but with the ``.dict`` extension or,
when the index gives the test a curve file of another name and there is no
DICT file of that name, the name of the test next to ``CurvesFiles.ini``, as
the workbook writes it: several tests may then share one recording, each with
its own DICT file. This file provides two
types of information that cannot be inferred from the curve file itself:

* the mapping between curve columns and the signal names expected by DyCoV,
* simulation parameters used to obtain the curves (event timing, etc.).

The simulation parameters must be filled in. When a DICT file declares one of
them without a value, DyCoV stops before simulating and names the file and the
option: replacing the missing value with a default would validate the model
against an event placed at another instant of time. The curves must also run
far enough past the end of the event to leave the comparison a window after
it: curves that end before are refused with a warning that gives the instant
they must reach, and the test runs as if they were missing.

For EUROSTAG and CSV files, the ``time`` entry of the ``[Curves-Dictionary]``
section must name the column that holds the time steps. The shipped DICT
templates leave it empty, and a curve file may name that column in its own
way: when the column is not found, DyCoV stops and names both the file and the
column it looked for. COMTRADE records carry their own time base, so they do
not need the entry.

The DICT file uses INI format, interpreted by Python's ``configparser``
module. The precise syntax is described in the
`Supported ini file structure <https://docs.python.org/3/library/configparser.html#supported-ini-file-structure>`_
documentation.


.. _producerCurves:

Producer Curves
---------------

Producer curves follow the same file format and DICT requirements as
:ref:`Reference Curves <referenceCurves>`. The key difference is their role:
producer curves represent the producer's response, not a reference baseline.

For **RMS Model Validation**, a single set of curve files is shared across
zones. The zone is identified through the PCS identifier in the filename
(``z1`` or ``z3``) and through a per-zone ``Producer.ini`` file. The
``ProducerCurves/`` directory is a self-contained entity, separate from the
Dynawo model examples:

.. code-block:: text

   ProducerCurves/
   └── PPM/
       ├── Producer/
       │   ├── CurvesFiles.ini
       │   ├── PCS_RTE-I16z1.<Benchmark>.<OC>.csv
       │   ├── PCS_RTE-I16z1.<Benchmark>.<OC>.dict
       │   ├── PCS_RTE-I16z3.<Benchmark>.<OC>.csv
       │   └── PCS_RTE-I16z3.<Benchmark>.<OC>.dict
       ├── Zone1/
       │   └── Producer.ini
       └── Zone3/
           └── Producer.ini

For **Electric Performance Verification**, there is no Zone 1 / Zone 3
distinction. A single ``Producer.ini`` covers the entire case:

.. code-block:: text

   ProducerCurves/
   └── PPM/
       ├── Producer/
       │   ├── CurvesFiles.ini
       │   ├── PCS_RTE-I*.csv
       │   └── PCS_RTE-I*.dict
       └── Producer.ini

Each folder of the directory, other than ``Zone1`` and ``Zone3``, is a
producer whose INI carries its name, next to the folder or in the zone folders.
A folder that no INI describes, such as the ``Results`` an earlier run left
there, is skipped with a warning, and the other producers are validated.

In an electric performance verification each producer is an installation of
its own, so the connection voltage and the maximum power at injection of its
INI give it its category, which decides whether PCS I5 applies to a storage
installation (see :ref:`pcs-i5`).

For a storage, the directory of a producer may also hold the curves of its
Grid Forming tests (``PCS_RTE-I18z1.<scenario>.<OC>``), the currents and the
voltage at the PGU terminals that are checked against envelopes; the
``[DEFAULT]`` section of its ``Producer.ini`` still describes the installation,
which decides whether those tests apply, and its ``[GFM Parameters]`` section
describes the PGU (see :ref:`Grid Forming tests in the performance
verification <gfm_performance>`).


.. _topologies:

Available Topologies
--------------------

DyCoV currently supports eight topologies to represent the producer model.
The topology is declared in the ``Producer.ini`` file and determines how
DyCoV connects the producer's equipment to the connection bus internally
(the PDR bus — or InternalNode1 for Zone 1 of the RMS model validation).

Every topology places a main transformer (``Main_Xfmr``) next to the PDR bus,
and the generating units hang from an internal bus (``Int_Bus``) behind it.
The group transformer of each unit is part of the unit's own dynamic model, so
it is not modelled as a separate block. When an internal network line is used
(the ``+i`` variants) it sits on the MV side of the main transformer, between it
and the internal bus, and the auxiliary load hangs from that same internal bus.
Only the main transformer regulates its ratio: the group and auxiliary load
transformers are fixed-ratio.

.. figure:: figs_topologies/s.png
    :width: 600px

    S and S+i topologies

* S
    Single :abbr:`gen (generator)`/:abbr:`WT (Wind Turbine)`/:abbr:`PV (Photovoltaic Array)`
* S+i
    Single :abbr:`gen (generator)`/:abbr:`WT (Wind Turbine)`/:abbr:`PV (Photovoltaic Array)` + Internal Network Line

.. figure:: figs_topologies/saux.png
    :width: 600px

    S+Aux and S+Aux+i topologies

* S+Aux
    Single :abbr:`gen (generator)`/:abbr:`WT (Wind Turbine)`/:abbr:`PV (Photovoltaic Array)` + Auxiliary Load
* S+Aux+i
    Single :abbr:`gen (generator)`/:abbr:`WT (Wind Turbine)`/:abbr:`PV (Photovoltaic Array)` + Auxiliary Load + Internal Network Line

.. figure:: figs_topologies/m.png
    :width: 600px

    M and M+i topologies

* M
    Multiple :abbr:`WT (Wind Turbine)`/:abbr:`PV (Photovoltaic Array)`
* M+i
    Multiple :abbr:`WT (Wind Turbine)`/:abbr:`PV (Photovoltaic Array)` + Internal Network Line

.. figure:: figs_topologies/maux.png
    :width: 600px

    M+Aux and M+Aux+i topologies

* M+Aux
    Multiple :abbr:`WT (Wind Turbine)`/:abbr:`PV (Photovoltaic Array)` + Auxiliary Load
* M+Aux+i
    Multiple :abbr:`WT (Wind Turbine)`/:abbr:`PV (Photovoltaic Array)` + Auxiliary Load + Internal Network Line

.. note::
   For Zone 1 :abbr:`WT (Wind Turbine)`/:abbr:`PV (Photovoltaic Array)` validation,
   only the S topology is allowed. Zone 1 stops at the internal node, so it has no
   main transformer; the unit is connected through its group transformer
   (``Group_Xfmr``), which is modelled explicitly only when the dynamic model
   declares ``ConverterLVControl = true``. Otherwise the converter already reaches
   the internal node through its own transformer and no external one is expected.

   .. figure:: figs_topologies/zone1.png
       :width: 500px

       S Topology


Generating input files
----------------------

If you have the RTE workbook describing the installation, ``dycov
excel2inputs`` writes every input file from it in one step:

.. code-block:: console

   dycov excel2inputs Producer.xlsx

The installation ships a blank workbook per standard, in the ``workbooks``
directory next to ``examples``: ``Producer_IEC.xlsx`` for the IEC 61400-27-1
models and ``Producer_WECC.xlsx`` for the WECC ones. Copy the one that matches
your model and fill it in. The ``format_version`` cell of its ``Infos générales
->`` sheet names the DyCoV release that changed its template last, and the
``standard`` cell next to it says whether it is IEC or WECC. A workbook that
names another version, none, or a standard DyCoV does not know is still read,
with a warning: rows that differ between the two templates would be dropped or
missing, so copy its data into the template of the release.

The workbook is the single source of truth: the model comes from its
``Model Map`` sheet, the electrical values from the ``Zone1a`` and ``Zone3``
sheets, the control parameters from the block sheets that ``Général`` selects,
and the reference curves from the two ``Signaux`` sheets. Below the parameters
of some IEC blocks, the template lays out the tables of the model — current
and reactive power limits, the plant controller's, the decoupling
protections' — one point per row: a point left empty keeps Dynawo's default,
and a table marked as belonging to the 2020 edition is left empty for a 2015
model. The 2015 plant controller reads six points of ``TableQwpUErr``, of which
the template gives three: the other three keep Dynawo's defaults, at 0.06,
0.07 and 0.08 pu, so the three you give stay below 0.06 pu. The current of the
turbine is bound by ``IMaxPu`` and ``IMaxDipPu`` and also by ``TableIpMaxUwt``
and ``TableIqMaxUwt``: left to Dynawo's defaults, the reactive current stays
under 0.33 pu between 0.925 and 1.075 pu of voltage, whatever ``IMaxPu`` says,
so give both. The IEC examples fill those two tables with Dynawo's defaults.
The 2020 plant controller bounds its reactive power reference by
``TableQwpMaxPwpFiltCom`` and ``TableQwpMinPwpFiltCom``, as functions of its
active power: left to Dynawo's defaults, they hold it within ±0.33 pu, so give
both when the plant controls its reactive power (``MwpqMode`` 0, 1 or 2). The
template states those defaults in the titles of the two tables, and the IEC
2020 examples fill them in with those values.
A boolean parameter takes ``True`` or ``False`` from the list of its cell;
``vrai``/``faux``, ``oui``/``non`` and ``1``/``0`` are read as well, and any
other value stops the conversion, naming the sheet and the parameter, since
Dynawo would read it as false. ``RefFlag``, in the ``REPC`` sheet of the WECC
template, is an integer instead, ``0`` for reactive power control and ``1`` for
voltage control, from the list of its cell; ``VFrzPu`` is named so, and
``FDbd1Pu``, the lower bound of the frequency deadband, is negative. A workbook
that gives ``RefFlag`` as a boolean, ``VFrz`` or a positive ``FDbd1Pu``, as the
Dynawo of earlier releases took them, stops the conversion, naming each one.
The ``Signaux zone 1`` sheet asks for the active
and reactive power at node 1 besides those at the point the converter controls:
the report draws them, without comparing them, and the PDF does so when that
point is node 2.
The command writes two trees next to the workbook — or under ``--output``, if
you give one:

.. code-block:: text

   Dynawo/Zone1/Producer.{dyd,par,ini}
   Dynawo/Zone3/Producer.{dyd,par,ini}
   ReferenceCurves/Producer/CurvesFiles.ini + one .dict per test + the .csv files

which is exactly what ``dycov validate`` expects, as ``-m Dynawo`` and
``ReferenceCurves``.

If you do not need to keep those files, ``dycov validate`` and ``dycov
performance`` take the workbook directly and do the conversion themselves:

.. code-block:: console

   dycov validate --excel Producer.xlsx
   dycov performance --excel Producer.xlsx

Both routes take the ``.csv`` files from the folder the ``Signaux`` sheets
name, and the conversion reports any it does not find there along with that
folder. Put them in it and convert again: a file copied next to the ``.dict``
files of the written tree is read by a run on that tree, but not by
``--excel``, which converts the workbook again and leaves its test without
reference curves.

Performance is a zone-3 workflow and needs no reference curves, so of
everything the conversion writes it uses only ``Dynawo/Zone3``. In both
commands the workbook replaces the other inputs: giving a model, curves or a
reference directory alongside it is refused.

The inputs are generated into a temporary directory next to the output
directory, removed when the run ends — the only input you keep is the
workbook, and the report names it instead of the directory that no longer
exists. The conversion is checked before the validation starts: if the
workbook leaves the curve metadata of a test blank, the run stops there saying
which tests are affected, rather than failing later when DyCoV tries to read
the reference curves.

The run reports what it could not complete rather than failing silently: the
blocks of ``Général`` whose parameter sheet contributed nothing, the ``.csv``
files named in the sheets that were not found in the results folder, a
signal sheet that names ``.csv`` files but whose tests table describes no test,
the tests whose curve metadata is still blank, and the tests the revision of the
DTR being validated runs that the workbook has no row for. The rows of the
signal sheets are read as the tests of that revision: the template has a row
for the tests of every revision, and a revision leaves out the rows it does not
run (the I7 swells at Qmin and Qmax in the revisions from 3.5 on, which run one
at Q = 0). Keep every row of the tests table, those your revision does not run
included, and leave the results file of a row blank when you have no record
for it: a row is read by its position among the rows of its fiche, so removing
one changes the meaning of the rows after it. A row that is needed and is absent,
empty or not a number is refused naming the sheet, the row and what was found,
so an unfilled workbook says so instead of producing half a model.

Every sheet, row and header name the command looks for lives in a
configuration file, ``excel_names.ini``. A copy of it, fully commented out,
sits in your configuration directory (``~/.config/dycov`` on Linux,
``%LOCALAPPDATA%\dycov`` on Windows): uncomment a name there and the command
reads your spelling instead of the one shipped, with no need to wait for a new
release.
