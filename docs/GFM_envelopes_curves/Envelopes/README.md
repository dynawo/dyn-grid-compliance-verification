# GFM Conformity Assessment - Envelopes

This directory contains a set of examples envelopes for GFM conformity assessment.
They correspond to the envelopes obtained by using the following parameters for the voltage source behind impedance equivalent representation of the installation:

* Nominal power: 100 MVA,
* Nominal voltage: 225 kV,
* Min and max active power: -/+ 120 MW
* Min and max reactive power: -/+ 30 MVAr
* Damping factor D: 250 (overdamped), 95 (underdamped)
* Inertia constant H: 5,
* Effective reactance Xeff: 0.27 pu

The envelopes corresponding to the different test cases are then available in the subdirectories.

The directories keep the names of the PCS of the set, but the tests are those of the DTR Fiche I18,
which DyCoV runs as `PCS_RTE-I18z1`. In EMT mode and with every optional operating point run, that
PCS gives, for the unit above, the responses of every file and the envelopes of the phase jumps and
of the steps of the voltage. Those of the SCR jumps and of the RoCoF tests keep the settings of
DyCoV, as agreed with RTE; given the settings of this set, it gives them too.
`tests/gfm/test_example_envelopes.py` checks both.

The files of `PCS_RTE-IGFM1/S_VolAngStep4` were generated with DyCoV, with the settings that reproduce
every other phase jump of this set file for file. In the set the DTR links they repeat those of
`S_VolAngStep3`, while the table of the Fiche I18 gives `S_VolAngStep4` the opposite jump,
−0.3·(Xeff + Xgrid) at SCRmin, which these files follow.
