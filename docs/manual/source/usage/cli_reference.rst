=============
CLI Reference
=============

This page documents all DyCoV command-line commands. The output shown for
each command is generated automatically from the tool itself, so it always
reflects the current version.

For usage examples and workflow context, see :ref:`get-started`.

----

dycov
-----

The main entry point. Run without arguments to see the available subcommands.

.. include:: helps/dycov.rst

----

dycov validate
--------------

Runs RMS model validation against a set of reference curves. Requires a Dynawo
model (``-m``), producer curves (``-c``), or the workbook that describes the
installation (``-e``). With a workbook, the model and its reference curves are
generated from it into a temporary directory next to the output directory,
removed when the run ends, so the reference directory is not given either and
the report names the workbook as its input.

.. include:: helps/validate.rst

----

dycov performance
-----------------

Runs electric performance verification against the applicable DTR PCSs.
Requires a Dynawo model (``-m``), producer curves (``-c``), or both — when
both are given, compliance is evaluated on the simulated curves only and the
producer curves are drawn in the figures as an overlay. It also takes the
workbook that describes the installation (``-e``), on its own: the model is
generated from it into a temporary directory next to the output directory,
removed when the run ends, and since performance is a zone-3 workflow, only
the ``Dynawo/Zone3`` half of the conversion is used.

.. include:: helps/performance.rst

----

dycov generate_gfm_envelopes
----------------------------

Computes GFM admissible response envelopes from the parameters of the unit.
No Dynawo model required — only a ``Producer.ini`` file.

.. include:: helps/generate_gfm_envelopes.rst

----

dycov excel2inputs
------------------

Writes the input files of a model — ``Producer.{dyd,par,ini}`` for both zones
and the reference-curve tree — from the workbook that describes it. The
workbook is the single source of truth; nothing else is asked for.

.. include:: helps/excel2inputs.rst

----

dycov anonymize
---------------

Produces an anonymized version of a set of curves, replacing signal names
with generic identifiers, adding a noise signal and, on request, removing the
oscillation the simulation adds or reducing the curves to the samples that
carry their shape.

.. include:: helps/anonymize.rst

----

dycov migrate_inputs
--------------------

Renames the magnitude keys of a producer's ``Producer.ini`` — ``p_max_injection``,
``u_nom``, ``q_max`` and the rest — from the ``*_at_PDR`` names DyCoV read before
version 1.3. Only the key of a declaration is rewritten, so values, comments and
layout survive and a file already using the current names comes back untouched.
Run it on the directory holding the input files; ``--dry-run`` reports what it
would change without writing. Inputs generated from a workbook need no migration.

.. include:: helps/migrate_inputs.rst

----

Shell completion
----------------

Every command, option and path argument documented above is completed with
``TAB``. The completion script is generated from the same parsers that define
the commands, so it never falls behind them:

.. code-block:: console

    dycov --print-completion bash

Both the native installer and the distribution image install that script and
load it from the environment, so in bash nothing else is needed. For another
shell, replace ``bash`` with ``zsh``, ``tcsh``, ``fish`` or ``powershell`` and
install the output where that shell looks for its completions.