# Changelog

What changes between releases for someone who uses DyCoV: the version of Dynawo the release is
built on, and anything a user has to do to their own producer model, workbook or configuration
before the new release will run it. Fixes that need nothing from the user are listed in one line;
the issue each one points at holds the explanation.

## Unreleased

### Fixed

- A grid given by its short-circuit ratio, as those of the Zone 1 tests of the Fiche I16, has the
  reactance the DTR gives it, Un²/(SCR·Pn), Pn being the maximum active power of the unit, or its
  maximum at consumption in a test run at it, where that value, computed on the SNom of the unit,
  was its impedance (#942).

## 1.4.0 — 2026-12-22

### Built on a newer nightly of Dynawo 2.0.0

This release ships the nightly of Dynawo's master of 17 December 2026, which `dynawo.sh version`
prints as `2.0.0 (rev:master-be2ceb7)`, where 1.3.0 shipped that of 19 October. Its IEC models give
the active and reactive power and the voltage at Node2, which the tool now reads where it computed
them from the voltage and the current there: the curves are the same, to the precision Dynawo
writes them with (#910). Its WECC models take three parameters of their plant controller
differently, which a producer model with one has to follow (#938, see the next section); any
other producer model that ran on 1.3.0 runs unchanged.

A Dynawo of your own has to be this nightly or a later one: no stable release of Dynawo has those
variables of the IEC models yet, nor that plant controller. On an older build, every test of an
IEC model warns in the log that Dynawo did not provide the curves at Node2, and the checks that
need them fail, so the report shows Non-compliant or Invalid tests that are not; a WECC model with
a plant controller does not run at all. A configuration that lists its own `[CurvesVariables]` no
longer needs `CurrentNode2Re` and `CurrentNode2Im`.

The verdicts of the examples do not change, and their curves move by about 1 % at most, most by
less than 0.01 %, but in the deepest voltage dip of the WECC plants: there they differ while the
voltage recovers, where one build or the other rings for a few milliseconds, in at most 12 samples
over at most 9 ms each time. The newer OpenModelica and solvers of this Dynawo settle a few
simulations differently, and the deep voltage dips of the WECC models end after a different number
of retries of the solver. Of the faults of `Photovoltaics/WECCVoltageSource4`, the high-impedance
one cleared in 500 ms now ends on the SIM solver, after IDA trips an assertion of the current
limiter of the model, and the permanent bolted one, which ended on SIM after running out of time on
IDA, now ends on IDA.

The two Grid Forming storage examples, new in this release, change more. The EPRI converter of
`BESS/GridFormingEpri` runs on IDA its RoCoF tests and two faults it needed SIM for, and the droop
converter of `BESS/GridFormingDroop` ends one fault on SIM, which changes their curves during those
faults. The fault `S_Fault4` of the EPRI converter at OC3 with a short-circuit ratio of 2 ends on
SIM too, and leaves the converter at 1.5 pu after the fault, as `S_Fault5` and `S_Fault6` do at
that point on IDA with either build; the IDA of the previous build brought it back to where it
started.

### The plant controller of the WECC models takes three parameters differently

The Dynawo of this release changes three parameters of REPC-A, the plant controller of the WECC
models (dynawo/dynawo#3708), and a producer model has to follow them:

- `RefFlag` is an integer: `1` (voltage control) where it was `true`, `0` (reactive power
  control) where it was `false`, and its type in the PAR is `INT`;
- `VFrz` is now `VFrzPu`;
- `FDbd1Pu`, the lower bound of the frequency deadband, takes its sign: the model used to negate
  the value it was given, so `0.001` is now `-0.001`.

Dynawo refuses a model that keeps either of the first two, but runs one that keeps a positive
`FDbd1Pu` no larger than `FDbd2Pu`, with a frequency deadband that no longer holds the nominal
frequency: at that frequency the plant leaves the active power it starts at, by 2 % of its nominal
apparent power in the storage example, without a word. The tool stops on any of the three as it
starts, naming each parameter and what to write (#938). The examples follow the new convention.

In the WECC workbook, `RefFlag` is an `integer` with a list of `0` and `1`, and the row of `VFrz`
is `VFrzPu`. `excel2inputs` stops in the same way on a workbook that keeps the previous
convention: change those two rows and write `FDbd1Pu` with its sign, or copy the data into
`workbooks/Producer_WECC.xlsx`. A `config.ini` that sets `RefFlag` itself, in the control-mode
sections of the WECC plants, writes `1` for `True` and `0` for `False`.

Dynawo ships the migration of this change as ticket 3583 of `sbin/updateXML`, which this build
cannot run: its script stops with a `SyntaxError`, and as written it would leave `FDbd1Pu`
positive in the plants of `WTG3WeccCurrentSource1`, `WTG3WeccCurrentSource2`,
`WTG4AWeccCurrentSource` and `WTG4BWeccCurrentSource`.

### Storage installations of types C and D are validated against the Fiche I16.2

The revision of the DTR of 20260723 gives a storage installation of type C or D its own version of
the Fiche I16, the Fiche I16.2. Its Zone 1 runs the setpoint steps on a grid of short-circuit
ratio 2 and simulates the tests of the Fiche I18 (Grid Forming); its Zone 3 has neither the fault
of the Fiche I5 nor the ramp of the grid frequency; both filter the curves at 30 Hz, on a common
sampling interval of 1 ms (#809).

DyCoV applies it to the installations the DTR puts in category C or D, which the tool computes
from the connection voltage and the maximum power at injection of the INI file of `Zone3/`, so
nothing has to be declared for it. A run that follows an earlier revision gives them the Fiche I16
of that revision, which has no Fiche I18 to repeat.

Zone 1 compares the curves the Fiche I16.1 compares, in every test: the active and reactive
power at the point the converter controls and the currents Ip and Iq at InternalNode2, with the
voltages at InternalNode1 and InternalNode2. The reference curves of the tests of the Fiche I18
declare them too, besides the curves that fiche asks for at the output of the unit.

The fiche asks for every test of the Fiche I18 at its operating conditions OC2 and OC3, and at the
others only when they drive the unit into current limitation, which the tool does not check on a
model: it runs them at OC1, OC4 and OC5, and at OC6 and OC7 of the grid voltage steps, only when
`run_OC1`, `run_OC4`, `run_OC5`, `run_OC6` or `run_OC7` is set to true in the `[PCS_RTE-I16z1]`
section of `config.ini` or of a description of your own of the PCS. As RTE reads the fiches, the
unbalanced faults of the Fiche I18 are left out, and so is its `S_Fault7`, which no profile
defines; `S_VolAngStep12` jumps the other way from `S_VolAngStep11`; the phase jumps and the
voltage steps are sized with the effective reactance of the ideal converter of the fiche, 0.27 pu,
whatever the unit's, so its events are those its tables print; and the active power of the
operating points is in pu of Pn, the maximum active power of Zone 1. The tests of the Fiche I18
that are not faults are tracking tests of the active current at InternalNode2, or of the reactive
one for a step of the grid voltage: besides their tracking errors, relative to the change of the
reference or to the peak of a transient, and their final error, a step of the grid voltage checks
the rise and settling times and the overshoot of the reactive current and reports its reaction time
without a verdict, and the other tests, transients the active current returns from, its settling
time and overshoot against the peak of the reference. The unit runs as delivered, as RTE asked,
and a ramp of the frequency starts from the power the unit settles at after the frequency reaches
its starting value. The jumps of the short-circuit ratio leave OC1 out, since at no power they
move no current and leave nothing to validate, and the recovery of the active power after a fault
is not timed at OC1, where there is no power to recover. The reference curves of the GFM examples
cover OC2 and OC3 only.

Two of the Grid Forming converters of Dynawo, the droop one and the EPRI one, can be the Zone 1
unit: the examples `BESS/GridFormingDroop` and `BESS/GridFormingEpri` are such installations, of
type C, with a WECC plant of 40 MW at 225 kV in Zone 3. The droop one keeps its transformer
inside, so its InternalNode2 is its filter capacitor, where it takes its references. The
`BESS/WECC` example, whose plant had that same size and so was of type C too, is now of 15 MW, a
type B: under this revision a storage installation of type C has to be Grid Forming, and its unit
is not.

### Fiche I5 applies to storage installations of type B alone from the DTR revision 20260723

The revision of the DTR of 20260723 asks the Fiche I5 of a storage installation of type B alone,
where the earlier revisions asked it of types B, C and D. Under that revision, the performance
verification of a storage installation of type C or D leaves PCS I5 out and says why in the log.
The tool computes the category as the DTR does, from the connection voltage and the maximum power
at injection of the producer's INI file, so nothing has to be declared for it (#743).

### The report shows the values each test ran with

Every simulated test now lists, next to the solver of its simulation, the conditions it ran with
once its definitions are resolved: the operating point, the short-circuit ratio or impedance and
the impedances of the grid, the impedance of the fault, including the one the high-impedance or
bolted fault search settled on, and the event and its step or the voltages of its dip or swell.
Powers are given in MW and Mvar as well as in pu, and voltages in kV, on the nominal voltage of the
bus of the test (#885). The same values are recorded in the `[Conditions]` section of the
`simulation_inputs.ini` of each test (#698).

### The Grid Forming tests of the DTR Fiche I18

The performance verification of a storage installation of type C or D, given its curves (`-c`),
checks the tests of the Fiche I18 that the revision 20260723 of the DTR adds: the curves of each
test against its envelope, generated from the `[GFM Parameters]` of the INI file of the producer
or read from the output of `dycov generate_gfm_envelopes` given with `-g`, and the damping of
the oscillations of their currents, estimated with the Matrix Pencil method the fiche names, of
which only the modes that oscillate in their window above the numerical noise count. Where RTE's
implementation fits six poles whatever the curve holds, the fit takes only the poles of the
modes present, which `damping_rank_tolerance` and `damping_rank_gap` of the `[GFM]` section set:
it finds a small, poorly damped oscillation on top of the transient of a test, which six poles
miss, and the kink of a current limit gives it no false one, though it can hide an oscillation
riding on it. A run on the Dynawo model of the installation (`-m`) simulates those tests on the
model of the PGU, which the `Zone1` subdirectory of the model holds as in a model validation, as
the Zone 1 of the Fiche I16.2 simulates their events, at the operating points of the fiche in pu
of `Pnom` (#897); without that directory it leaves them out, as does a run on an earlier revision
or for an installation of another type. The curves of a test hold the active and
reactive currents and the voltage at Node 1, the terminals of the PGU, unfiltered, since the
fiche sets no filter for them. They cover the whole
envelope, or stop once they show the steady state of the unit, inside the final band of the
envelope over their last second (`steady_state_duration` of `[GFM]`), and are then checked over
the time they cover. As in the Fiche I16.2, the tests run at OC2 and OC3, and at the operating points the fiche
asks for only under current limitation (OC1, OC4 and OC5, and OC6 and OC7 of the steps of the
voltage) when `run_OC1` … `run_OC7` is set to true in the `[PCS_RTE-I18z1]` section; the envelope
generation leaves them out the same way. A run on an earlier revision says it runs no Grid Forming
test, and that the envelopes given with `-g` are not used. The values of `[GFM Parameters]` are
checked for every test whose envelopes they give, as the envelope generation checks them, so a
value no envelope can use, such as a `Pnom` of 0 or a negative D, makes the tests of the unit
invalid instead of stopping the run; with `-g` they are not used. The options of `[GFM]` a user changes mark only the Grid Forming tests as departing from the
norm.

The INI file of a Grid Forming unit declares what it is, `generator_type = BESS` or `PPM`, and
`dycov generate_gfm_envelopes` stops without it: a storage unit gets the Fiche I18, a power park
module the four tests agreed with RTE before it. The command now writes a PDF report of the envelopes, the INI dump of every
test and a `results.json` describing its envelopes, which the performance verification reads back
with `-g`, and stops when the file gives nothing to generate them from. Since it builds a report, it
checks for LaTeX before it starts, as the verification does. Run for every PCS of the unit, it
ends with an error when the revision of the DTR gives it no Grid Forming test, as an earlier
revision does a storage unit, and it rejects a `Pnom` that is not above zero.

The `[GFM Parameters]` section describes the PGU, apart from the installation that `[DEFAULT]`
describes in a performance verification: its `Pnom` and, when they differ, its
`p_max_injection`, `p_max_consumption`, `q_max` and `q_min`. It may also declare `Imax`, the
short-duration maximum current the fiche asks the manufacturer to define, which bounds every
envelope, and `emt = true` when the curves of the unit come from EMT simulations. The Fiche I18
fixes the effective reactance, 0.27 pu, and the inertia, H = 5 s, of its events and envelopes,
whatever the producer declares, and the values RTE sets otherwise go in a description of the
user (`Xeff` and `H`). A storage unit still gives `Dmax`, `Dmin` and `H` as every Grid Forming
unit does (or the single `D` and `H` of earlier releases), though the H the fiche fixes prevails:
its tests stop for a file that gives the set of each regime instead. The fiche takes Pn,
the rated active power of the PGU, as the base of all of it, which `[GFM Parameters]` declares as
`Pnom` in place of the former `Snom`: rename it, since `Snom` is read as `Pnom`, with a warning,
until the next release only. The values in pu of every Grid Forming test are in pu of `Pnom`, and
the active power of the operating points of the fiche and of the four tests of a power park module
is a fraction of it (`0.95*Pnom`), where it was one of Pmax, as is the power the envelopes hold the
unit to near its limits; a description of your own that writes `0.95*Pmax` keeps that meaning. An
operating point beyond the limits of the unit is warned of. The phase jumps of the fiche vary the
damping and the inertia by 15 %, as the example envelopes the fiche links do.

The Grid Forming templates of the user move by kind of unit, as the tool's do: a PCS under
`templates/PCS/gfm/` or `templates/reports/gfm/` goes under `gfm/PPM/` or `gfm/BESS/`, and the
tool warns of one left where it was. `SCRmax` of `[GFM]` is now 20, the maximum short-circuit
ratio of the fiche, and the 10 it was before is `SCRmed`: a description of the user that names
`SCRmax` is warned of.

### The revision of the DTR is set in the configuration

The configuration the tool ships no longer names a revision of the DTR, and `--dtr` is gone from
the command line and from `tools/scripts/test_tool.sh`. Set `current` in the `[DTR]` section of
`config.ini`, or of the file given with `--user-config`, to the revision in force when the PTF of
the installation was signed. A run that finds none, or one the tool does not implement, stops and
lists the revisions it implements (#753). The configuration in your home directory is brought to
the new version the first time the release runs, so that it gains the `[DTR]` section, and keeps
every value you set, also those of options its template leaves commented out or does not carry,
which such an update dropped until now (#662, #665).

### Two more revisions of the DTR, and the reactance b of the later ones

Besides `20240215` and `20260723`, the tool implements `20250801`, which carries revision 3.4 of
article 8.3.3, and `20251013`, which carries revision 3.5 (#641, #642). Under `20250801`, at 110 kV
and above, a unit that does not store energy is of type D from 30 MW, and everything else follows
the base. `20251013` is `20260723` without the Fiches I16.2 and I18 of the storage installations of
types C and D and without the withdrawal of their Fiche I5.

Under `20251013` and `20260723`, a unit connected at HTB1 takes the reactance b those revisions
give it: 0.3 for a power park module below 250 MW and for a storage unit of any power, where both
took 0.2 below 50 MW, as they still do under the earlier revisions. That reactance sets the line
reactances of the fiches I2, I5, I10 and I16 zone 3 and the reactance of the impedant fault, so the
verdicts of a unit of less than 50 MW at HTB1 under `20260723` may differ from those of 1.3.0. The
short-circuit impedance Zcc of these revisions is taken at Un, which changes only the value the
report and the `[Conditions]` of its tests show (#642).

### A storage installation declares its maximum power at consumption

A performance verification of a storage installation, on its model or on its curves, reads the
maximum power at consumption from `p_max_consumption`, in the `[DEFAULT]` section of its
`Producer.ini`, and now stops, as a model validation already did, when the file does not give it:
on a model, its tests in consumption ran at zero power and still got a verdict. Add it to the INI
of a storage installation that lacks it (#680).

### Zone 1 of a storage unit runs each case of the Fiche I16 once

Zone 1 of the Fiche I16 of a storage unit ran every case of its Table 1 twice, once at the maximum
power at injection and once at the maximum power at consumption: 24 tests where the table has 12,
some at points the table does not ask for, such as case 6, which gives Pn, run consuming. It now
runs each case once, as the table writes it: Pn is the maximum power at injection where the unit
injects, and the maximum power at consumption where it takes power (cases 7, 10, 15 and 18). The
tests are named as those of a PPM, without the `Injection` and `Consumption` suffixes, which Zone 3
and the performance verification keep, and `dycov excel2inputs` writes one file for each case of
the Zone 1 sheet. The Fiche I16.2 runs its setpoint steps once too: three tests where it ran six.

Zone 1 reference curves of a storage unit made for an earlier release are not found under the new
names, and their tests end as missing their reference curves. Name each case without the suffix in
`CurvesFiles.ini`, pointing it to its `…Injection` record, or rename the files. Where the case
takes power (cases 7, 10, 15 and 18), that record took `p_max_injection`: it still holds if
`p_max_consumption` is the same, and otherwise the case is to be recorded again at
`p_max_consumption`. The `…Consumption` records are no longer read (#903).

### Workbooks name the version of their template

`dycov excel2inputs`, and `validate` and `performance` with `--excel`, warn when a workbook names
a template other than the one the release reads, in the `format_version` cell of its
`Infos générales ->` sheet: rows that differ between the two would be dropped or missing. The
templates of 1.2.1 said 1.2.1 and those of 1.3.0 said 1.0.0, so every workbook made on them is
warned about: copy its data into `workbooks/Producer_IEC.xlsx` or `workbooks/Producer_WECC.xlsx`,
whose rows the next sections describe (#701).

### The fault searches run on the simplified solver

The searches for the impedance of the high-impedance and bolted faults run each of their
simulations on the SIM solver and stop it 2 s after the fault is cleared, or 2 s after a permanent
fault starts. A simulation that fails is retried as any other and, if SIM still cannot simulate it,
simulated again on the solver of the test; a high-impedance search that ends without its dip on
SIM, whose dip may jump past the target, is run again on the solver of the test. The test is then
simulated as before. The impedance they settle on may differ slightly from the one they found on
IDA. `fault_search_solver_lib` and `fault_search_time_after_clearing`, in `[Dynawo]`, change both
(#644, #830).

### The phase jump envelopes of `PCS_RTE-IGFM1` follow the transfer function of the converter

The envelopes of the phase jumps of `PCS_RTE-IGFM1` are built as RTE now builds its own: from the
simulated response of the transfer function of the converter, a virtual synchronous machine whose
PLL is a washout filter, whatever its damping. They change for every unit, since that response
oscillates for values of D the former formulas treated as overdamped (#760). The decay of its
peaks is timed on the response itself, as agreed with RTE, rather than when the peaks fall below
5 % as in RTE's notebook: over the levels from 2.5 % to 10 % of the largest peak, so that close
values of D give close envelopes, and until the response dies out, past the end of the curves if
need be, so that the envelopes do not depend on where the curves end.

Its tests name the new calculator, `calculator = PhaseJumpTransferFunction`, and its PCS sets it
up: `RatioMin` and `RatioMax` at 0.7 and 1.3, now varying H and D in opposite directions;
`Tpll`, the time constant of the PLL filter; `KddSlope` and `KddOffset`, the linear fit of the
angle damping on D; and `MarginLowDelay`, the delay of the response scaled by `MarginLow`. Without
them, or with a `Tpll` of 0, the calculator takes the values of RTE's notebook: 0.01 s, 0.1656,
2.0022 and 0.01 s. It ignores `PmaxMOISTunnel` and `PminMOISTunnel`: its envelopes stop at the
limits of the unit and, on the inner side, at ±(1 − tunnel), and no longer collapse to a flat
0.95 pu.

Any other phase jump PCS keeps `calculator = PhaseJump` and the envelopes it had, and so does a
whole copy of `PCS_RTE-IGFM1` of your own in the configuration directory. A copy that sets only
some keys takes the others from the packaged PCS, the new calculator and its `RatioMin` and
`RatioMax` of 0.7 and 1.3 included: to keep the former envelopes, set `calculator = PhaseJump`,
`RatioMin = 0.9` and `RatioMax = 1.1` in it. Name the new calculator in the tests of a PCS of your
own, and set the values above, to move it to the new method.

### The IEC workbook carries the tables of the models

The IEC template, now version 1.4.0, lays out the tables its models read point by point: the
current and reactive power limits of the turbine, the tables of the plant controller and the
decoupling protection curves, which the previous template listed one parameter per row. Copy the
data of a workbook made on the template of 1.3.0 into `workbooks/Producer_IEC.xlsx`: it is still
read, with a warning, and its protection curves written as before (#394).

The IEC examples fill in the two current-limit tables of their turbines, `TableIpMaxUwt` and
`TableIqMaxUwt`, in their workbooks and PAR files, with the values Dynawo gives them by default,
so their results do not change. Those tables bound the currents along with `IMaxPu` and
`IMaxDipPu`, the reactive one to 0.33 pu around the nominal voltage: a model built from an example
now shows them, to be adapted with the current limits (#789).

The IEC template states the reactive limits Dynawo gives the 2020 plant controller when its
tables `TableQwpMaxPwpFiltCom` and `TableQwpMinPwpFiltCom` are left empty, 0.33 pu either way
whatever the active power, and the second one is now labelled QMin, where it read QMax. The IEC
2020 examples fill both tables in with those values, in their workbooks and PAR files, so their
results do not change: a model built from an example now shows them, to be adapted with the
reactive limits of the plant (#848).

### The workbooks carry the tests of every revision of the DTR

The rows of the signal sheets are read as the tests of the revision of the DTR being validated,
so the records a workbook gives reach the tests that revision runs. Both templates, the WECC one
now version 1.4.0 as well, carry a row for every test of every revision: a second I5 row, the
impedant fault, after the bolted one, and a third I7 row, the swell at Q = 0, which the revisions
from 3.5 on run instead of the two of the base. Copy the data of a workbook made on an earlier
template into `workbooks/Producer_IEC.xlsx` or `workbooks/Producer_WECC.xlsx` and fill the new
rows: a workbook without them is still read, and the conversion names the tests it has no row
for (#679).

### The workbooks offer True or False for every boolean parameter

Every boolean parameter of both templates takes `True` or `False` from a list, and the conversion
writes it as Dynawo reads it, `true` or `false`. A cell holding any other value, which Dynawo read
as false without a word, now stops the conversion and names the sheet and the parameter;
`vrai`/`faux`, `oui`/`non` and `1`/`0` are read too. The `Signaux zone 1` sheet gains two rows,
the active and reactive power at node 1, which the report draws next to those at the point the
converter controls. Copy the data of a workbook made on an earlier template into
`workbooks/Producer_IEC.xlsx` or `workbooks/Producer_WECC.xlsx` to get both: a workbook without
them is still read (#829).

### Your report templates replace the packaged ones

A report template in `templates/reports` of the configuration directory replaces the packaged one
of the same name, and the one of the revision of the DTR, as the manual says; until now they
overwrote it. A copy of a packaged template left there now hides the packaged one, and the
corrections later releases bring to it, so remove the copies you do not mean to change (#686).

### A copy of `commonz1.tex` names the schematic of its unit

The report of each Zone 1 unit draws its own schematic, which `commonz1.tex` names through
`\ProducerFiles`. A copy of `commonz1.tex` among your report templates made on an earlier release
still names the shared template, and its report draws both circuits one over the other: copy it
again from the package, or write `\ProducerFiles.circuit_z1_fault.tikz` and
`\ProducerFiles.circuit_z1_setpoint.tikz` where it names the schematics (#793). Such a copy also
lacks the figure of the frequency of the converter that the RoCoF tests of the Fiche I16.2 draw
(#813), and the node the converter of a Dynawo model controls, InternalNode1 or InternalNode2,
which the captions of its active and reactive power now name in parentheses (#902).

### A Grid Forming unit gives Dmax, Dmin and H

The `[GFM Parameters]` of a Grid Forming unit give its damping and inertia as RTE names them for
every test: `Dmax` and `Dmin`, the highest and the lowest damping of the unit, and `H`, its inertia.
The envelopes of both dampings are merged into the widest band, as the two regimes of the former
hybrid mode were, and a unit with a single damping gives `Dmax = Dmin` (#762). The figures give
both dampings and draw the response at each, and the dumps and the envelopes `save_all_envelopes`
keeps are named after them (`Dmax`, `Dmin`).

`Dmax`, `Dmin` and `H` go together: a file that gives one of them without the others, or no
damping and inertia at all, stops the run before any envelope, where it ended without envelopes
yet with success. A PCS may still fix any of them for its tests, the most specific section
prevailing, and a `D` it fixes stands for `Dmax` and `Dmin` alike. Its tests stop when a value it
fixes is not valid, where it was ignored or used as it came, and when it fixes a key of the form
the file does not use, where it was ignored or changed which sets were merged.

The former keys, `D` with `H`, or `D_Overdamped`, `H_Overdamped`, `D_Underdamped` and
`H_Underdamped`, are still read for this release, with a warning, when the file gives neither
`Dmax` nor `Dmin`, and their outputs keep their names; rename them, since a later release will not
read them. The GFM examples give the new keys, and the `Fusion` one now merges the dampings 250
and 80 at an inertia of 5 s.

### The logo at the root of your report templates is used

The logo `TSO_logo.pdf`, the placeholder of a missing figure `fig_placeholder.pdf` and the
illustration of the appendix `step_response_characteristics.png` placed at the root of
`templates/reports` of the configuration directory replace the packaged ones in every report:
the report never read that folder, and every run put the packaged logo and placeholder back
there. The copies that earlier releases left there are now taken as yours, so delete them unless
you replaced them, or a later change of the packaged ones will not reach your reports (#893).

### The captions of the powers of Zone 1 name the node the converter controls

In the report of a Zone 1 Dynawo model, the figures of the active and reactive power at the point
the converter controls name that node in their caption, InternalNode1 or InternalNode2. Curves
supplied without a model do not state it, and their captions stay without it (#902).

### The Grid Forming figures say what each curve is

The legend of the Grid Forming figures names each curve for what it is: `Ideal response`,
`Envelopes`, and `Provided curve` or `Simulated`, as the curve comes from the producer or from a
simulation of the model; when the unit gives two dampings, the response and the envelopes of each
are named after it. The magnitude is on the axis, and every curve is at Node 1, the terminals of
the PGU, which the caption of each test page says; the parameters of the figure, and
`results.json`, give the steps of the voltage and of its angle there as `ΔV_Node1` and `Δθ_Node1`
(#943). The figure of a test of the Fiche I18 simulated on the model also draws the curve before
the event, over the share of the figure that `graph_preevent_trange_pct` of `[Figures]` gives the
Dynawo figures; the checks, the CSV file and `results.json` keep the time of the envelopes (#940).

### Fixed

- The impedant three-phase fault of the fiches I5 and I16 zone 3 has the reactance the DTR gives
  it, from the Pmax of the test, the SNom of the unit and its reactance b, where it was bolted,
  the same test as the bolted fault (#708).
- The instant the voltage recovers above 0.85 pu after a fault, which the checks of the fiches
  I4, I5 and I6 time the recovery of the power from, is found on curves of any sampling: on
  curves sampled on a regular grid, as field records are, it came out at the event, and those
  times were measured from the start of the fault (#682).
- The reaction, rise and settling times and the overshoot of a model validation pass when their
  error relative to the reference, the one the report shows, is within the threshold: a slower
  or larger value passed up to 11.1 % with a threshold of 10 % (#693).
- The reaction and rise times of a curve that starts at the instant of its event are measured from
  its first value, where they started from its last one and came out as zero (#924).
- The tracking errors and step-response indicators of a model validation are relative to the step
  itself when it is a step of voltage or frequency, those of the voltage setpoint and of the grid
  voltage among them, where the step was scaled by the power base of the unit, as only the steps of
  power must be: their criteria were up to 400 times more lenient for units of a few MVA or less,
  and stricter above 100 MVA (#677).
- The reaction and rise times of a test whose response returns to its start, as its
  `transient_response` declares, are measured towards the peak of the response, as its overshoot
  is, and are zero for a curve that does not move, where they aimed at a fixed 0.1 or 0.9 pu above
  its start when it ended within 1e-6 of it, so the rounding of its last value decided the result
  (#925).
- A simulation that Dynawo ends as a success after the voltages, powers or currents of the PDR or
  of the units diverged, beyond `divergence_voltage_limit` and `divergence_power_limit` of
  `[Dynawo]`, or reached a value that is not finite, is retried, and fails if it diverges still;
  the fault searches take it as a failed step, where a diverged run steered them the wrong way
  (#675).
- A simulation that Dynawo rejects for an error in its inputs, such as a parameter missing from
  a PAR file, fails at once with Dynawo's message, where it was retried four times as a numerical
  failure (#700).
- With `solver_lib = dynawo_SolverSIM`, the retries of a failed simulation reduce the
  `minimalAcceptableStep` of SIM, the solver in use, where they reduced that of IDA, which then ran
  with it after the switch while the report gave its configured value (#702).
- A failed simulation is reported as a time out only when it runs past the simulation time
  limit, where it was as soon as an earlier test of its benchmark had taken less (#692).
- The failure message of a simulation gives the path of the Dynawo log where the results keep
  it, where it left out the producer directory (#707).
- A performance check whose curve is missing is reported as not computable and its test as not
  compliant, where the rotor angle stability, AVR_5, freq_1, static_diff and imax_reac passed
  without it (#676).
- A fault test whose curves do not declare the maximum current of the generator leaves its check
  of the reactive current without a verdict and names the missing value, where the test ended as
  invalid with a stack trace (#669).
- The voltage and power figures of the performance verification draw the bands their checks measure
  against, ±5 or 10 % of the change of the voltage or of the final power, where they drew ±X % of 1
  pu around the final value, or of the final value when it was above 1 pu (#694).
- The Islanding test of power park modules and storage draws the frequency of the synchronous
  condenser of its TSO model, the one `freq_1` checks, in a figure of its own with the band of
  `freq_1`, where it drew that band over the frequency the first unit measures (#625).
- The DYD, PAR and INI of a producer are matched by their own names, so a folder named like
  `WindPark` or `Parc_eolien`, or a Zone 1 unit whose name ends another one's, no longer makes the
  tool read the wrong file or stop (#689).
- In model validation, the index DyCoV generates in an empty directory of reference curves is
  written at its root, one for Zone 3 and one per Zone 1 model, and the user is asked to complete
  it, where the run stopped with an error (#683).
- A subdirectory of the curves directory that no INI describes, such as the `Results` that
  `generate_gfm_envelopes` writes beside its INI, is skipped with a warning, where it ended the
  whole performance run and lost the results of the other producers (#687).
- A PCS given with `-p` that does not apply to the model, or does not exist, is reported and left
  out, where the run then stopped with "'bool' object is not iterable" (#738).
- The prompt to overwrite a results directory deletes it only on `y` or `yes`, keeps it on `n`,
  `no` or Enter, and asks again on anything else, where any other answer deleted it (#690).
- A `--user-config` file that does not exist or cannot be read stops the command with an error
  naming it, where the run went on with the default configuration while the log said it was loaded
  (#691).
- An invalid value of the `--user-config` file is reported at its own line there, where the error
  named the line of the default in the packaged description of the PCS (#739).
- The workers of a parallel run keep the configuration of the run, the revision of the DTR and the
  file given with `--user-config` included, when they start with `forkserver`, the default of Linux
  from Python 3.14, or with `spawn`: they ran the default configuration while the log and the
  report named the requested one (#678).
- A terminated worker of a parallel run no longer prints a `SystemExit` traceback on the console
  (#706).
- `--curves-only` runs need no pdflatex, since they build no report, and a missing pdflatex is
  reported as such, where it was blamed on the Dynawo launcher (#703).
- The reports of the three-phase faults of the fiches I5 and I16 zone 3 describe the fault as the
  TSO model applies it, `Line4` being a `LineFault` faulted at 1 % of its length from the PDR
  (#737).
- In the step-response tables of the reports, every time not calculated because its reference is
  zero points to the note that explains it, where the rows after the first pointed to a note 1
  that does not exist (#747).
- The TSO models whose infinite bus follows a table of the grid voltage, those of the fiches I6
  and I7, of the voltage step of I16 zone 1 and of the dip and swell of I16 zone 3, no longer set
  a nominal voltage that bus does not have, which Dynawo ignored: the results do not change
  (#705).
- `tools/scripts/fetch_example_curves.sh` updates a clone that already holds a set of curves, where
  it ended in an error and kept the record of the previous set (#674).
- `tools/scripts/test_tool.sh` runs its Grid Forming phase and fails when a command of DyCoV fails,
  where it called a command that no longer exists and passed (#699).
- The summary table of the PDF report lists every test, page after page: it was cut at the end of
  its first page, so a run of more than about 56 tests, as every one of the Fiche I16.2 is, lost
  the rows after it, those of Zone 3 and of the failed tests among them.
- The report of a PCS of many tests no longer holds the curves of all of them in memory, which
  made the full report of the Zone 1 of a storage installation of type C or D exceed 6 GB: the
  curves of each test wait on disk until the report draws them.
- The IEC wind power plants of zone 3 are measured at Node2 itself, as the turbines of zone 1
  are since 1.3.0. With the low-voltage transformer inside the converter model
  (`WPP_ConverterLVControl = false`), their voltage and powers there were read on its grid side,
  at Node1, and so were the currents at Node2 the tool derives from them (#634).
- Every test an F16 declaration names is run, recorded or not, and one without its record ends as
  missing its reference curves, where the notes of 1.3.0 said only the recorded ones run: declare
  only the tests recorded (#684).
- The page of a model-validation test without reference curves gives the dynamic behaviour of
  the simulated curves, where it always said "unstable"; when it cannot be told, it says N/A
  (#685).
- The reports prepared in parallel read whole LaTeX templates, the ones of the revision and of the
  user included: a report of Zone 1 could read a schematic or a shared template another one was
  copying, or the shipped one a revision or the user replaces, and draw a truncated schematic or
  lose that template (#849).
- Reference or producer curves that end before the comparison can read them after their event
  are refused with a warning that names the dictionary, the instant of the event, the end of the
  curves and the instant they must reach, and the test runs as if they were missing: an event at
  or after their end, a fault cleared after it or one cleared too close to it ended the test as
  invalid, most often with a stack trace (#862).
- `generate_gfm_envelopes` keeps the envelopes of every PCS when one it lists generates none,
  because it is not a valid PCS, its description cannot be read or its generation stopped before
  its first envelope: it reports that PCS and leaves it out, where it stopped there and lost the
  envelopes of the PCS listed after it (#688).
- The reports of fiche I16 zone 1 give the 500 ms high-impedance fault as a dip of 0.7 Un, where
  they said V = 0.7 Un: the voltage falls to 0.3 Un (#697).
- A test whose curves file has a name of its own in `CurvesFiles.ini` takes the `.dict` named
  after the test when there is none of the name of that file, as a workbook writes them, so a
  `.csv` named freely in its tests table reaches its test, where the test ended as missing its
  curves (#863).
- The Zone 1 schematic of the report follows the Zone 1 model in a parallel validation too, where
  it drew the group transformer or left it out depending on which PCS prepared its report first
  (#740).
- The PDF report is built when the execution of a PCS was aborted during its tests, with the
  pages of the others: when no other PCS of its zone had prepared its pages, the report missed
  the LaTeX file the pages of that zone share, and its logo when no PCS of the run had, and the
  run lost the whole PDF (#851).
- A power park module of 250 MW or more connected at HTB1 takes the reactance b the DTR gives it,
  0.54 up to 800 MW and 0.6 above, where it took 0.3: its line reactances in the fiches I2, I5,
  I10 and I16 zone 3, and the reactance of the impedant fault, change with it. Such a unit reads
  its steps of b from `HTB1_reactance_b_PPM` and the powers between them from `HTB1_p_max_PPM`,
  so a configuration that changed them through `HTB1_reactance_b_low`, `_b_high` or
  `HTB1_p_max` now changes those two keys instead (#744).
- `anonymize` writes under its output directory one folder per producer of the curves it is
  given, each with its index `CurvesFiles.ini`, where a tree of producer folders stopped it with
  "Cannot save file into a non-existent directory". It leaves the curves it is given as they were:
  it wrote their index into them, rewrote their dictionaries and deleted their simulation records,
  and gave the output no index. The index it writes names only the files it anonymized and none
  of the columns of the producer's files (#864).
- `--user-config`, `--debug` and `--diagnostic` go before the command or after it, where after it
  they stopped the run with "unrecognized arguments" (#854).
- `anonymize` reads the dictionary of a test whose curves file has another name, as the workbook
  writes it, where it declared the event of that test at t = 0: the anonymized curves declare the
  event of each test, also when several tests share one file (#870).
- Producer curves that declare their event at another instant than the reference curves are
  compared at the event they are aligned on, where the windows and the indicators of the test
  stayed at the event of the producer curves: a small difference compared the curves at the
  wrong instants, and a large one ended the test as invalid (#874).
- The SCR jump no longer marks its envelopes as inconsistent when the variations of D and H fall
  on both sides of critical damping: each takes the response of its own regime, as in the RoCoF
  (#761).
- `generate_gfm_envelopes` reads the producer file `-i` names and no other INI of its folder, and
  stops when that file does not exist (#766).
- The native installation lists `tex-gyre`, the fonts of the PDF manual the installer compiles,
  and the installer checks for them before it starts (#768).
- A signal sheet of a workbook keeps its tests when its results folder, a file or a note holds
  the word "Cas" or "Fiche": the cases of its tests table were looked for in the first cell of
  the sheet holding that word, which a folder such as `.../Fiches/...` or `.../test_cases/...`
  does, so the sheet described no test, silently. The tests table is now the one whose header
  names the cases and the results file, and a sheet whose `.csv` files reach no test says so
  (#861).
- The figures of the GFM RoCoF tests give their initial frequency and RoCoF in Hz with the
  nominal frequency of the configuration, where they took 50 Hz (#770).
- The continuous integration runs on pushes to master as well, builds the wheel and runs the tests
  once, against the installed package, on current versions of its actions (#844).
- The Epsilon of the GFM SCR jump figures is that of the producer's D and H, not that of one of
  their variations, and a run that merges two dampings leaves it out (#771).
- A run whose process group is told to end, as a closed terminal does, ends within 15 s of the
  signal even when its pool waits for a worker it can no longer start, the signal having also ended
  the process that starts them. Such a run says on its error output that its shutdown did not end
  (#850).
- The GFM envelopes scale the base angular frequency `Wb` of the PCS, given for 50 Hz, to the
  nominal frequency of the configuration (#779).
- The native installer, the image and `build_and_install.sh` install the dependencies at the
  versions `uv.lock` pins, which the release is tested with, where each installation took the
  latest ones of the day (#841).
- The SCR jump envelopes keep their shape outside the 30 ms hold after the event when the
  producer's minimum power is above zero or its maximum below zero (#780).
- The minimum versions of numpy, pandas, SciPy, matplotlib and lxml are the oldest ones that
  install on each Python version the tool supports, 3.13 and 3.14, and pass the tests, where they
  named versions that do not install there. On pandas 2 the filter of the curves no longer
  changes the curves it is given (#840).
- In a model with several Zone 1 units, the report draws for each unit its own Zone 1
  schematic, where every unit got that of the unit rendered last (#793).
- `tools/dynawo_par`, which the conversion of workbooks of the package replaced, is retired, and so
  are the `dynawo-pypowsybl` extra, the `-p` option of `build_and_install.sh` and the tools of the
  PyPowSyBl study, whose conclusions stay in the design documents. The package says it runs on
  Linux and points its bug tracker at the issues of the repository, and no longer lists a data
  file it does not ship (#847).
- `generate_gfm_envelopes` stops, naming each value, when the producer's D, H or Xeff cannot give
  envelopes (#782).
- `dycov anonymize` asks for its output directory, `-o`, without which it ended with a TypeError,
  and for the curves to anonymize, `--curves` or `--results`. It refuses an output directory that is
  or holds the `--curves` one, which it emptied, deleting the curves it was given (#836).
- A list of the configuration may have spaces around its commas, or a comma at its end: a PCS
  listed after a space was looked for with that space in its name, and the run stopped with an
  error that said nothing about the cause. The voltage figure of the swell of fiche I16 zone 3
  for storage units, left out by such a space in the shipped description, is back (#792).
- The index DyCoV generates in an empty directory of reference curves lists the tests of the
  Fiche I16 the installation runs, as the description of its PCS gives them for the selected
  revision of the DTR and its category: a storage of type C or D gets those of the Fiche I16.2,
  where every model got the tests of the base revision of I16 (#835).
- A producer model without its `Producer.ini`, its DYD or its PAR file ends the run with a single
  error that names the file and the directory it was looked for in, where it ended in a
  `TypeError` and a stack trace, or named no directory. A model directory of the other
  verification, such as the one of a model validation given to `performance`, is told this way;
  a Zone 1 unit without its DYD is not a unit of the model, and the count of units tells it
  (#637).
- The voltage setpoint step of a Zone 1 unit that controls the voltage at InternalNode2 is checked
  on the voltage there, which its figure draws the setpoint over, where its tracking errors and
  step-response indicators were measured on the voltage at InternalNode1 (#834).
- The dip a permanent bolted fault or a voltage table makes is measured to its real depth: the
  first measured none, and the second was measured from inside the smoothed step of the table, at
  about half its depth. The report draws the target of reactive current from it in the tests that
  check `imax_reac` (#814).
- A Zone 1 test of a power park module that ends without curves, a fault whose dip is out of
  reach for instance, no longer leaves the run without its PDF: its page says the test produced
  no curve, as the pages of storage already did, and a fault whose dip is out of reach says it
  was not simulated for that reason. A copy of the `commonz1.tex` of the power park modules in
  your report templates still stops the PDF on such a page: copy it again (#831).
- Every test of a parallel run gets its interactive HTML page: when the reports of several PCS
  were prepared at the same time, one could fail to create the HTML folder another had just
  created, and the page of its test was left out (#815).
- An optional number of the producer INI left empty, `Xeff` of `[GFM Parameters]`,
  `p_min_injection`, `p_min_consumption`, `p_max_consumption` or `s_nom`, reads as not given, where
  it stopped the run before its first test (#832).
- The ramp of the grid frequency of the Fiche I16 in Zone 3 is the one its PCS description declares:
  the simulation applied the start, the duration and the height written in the grid model, so a
  description of your own, a revision or a declaration of the Fiche F16 that changed them moved
  only the checks and the report, and so did reference curves that put the event at another
  instant (#816).
- The conversion of a workbook reports each missing `.csv` along with the folder its signal sheet
  names, which `excel2inputs` and `--excel` both read; it advised putting the file next to the
  `.dict` files, where `--excel`, converting the workbook again elsewhere, never sees it. A sheet
  whose folder cell is empty names no folder, where it took the text of a header for one (#839).
- The page of a test without reference curves no longer lists the curves missing from the record
  of the test before it in the same benchmark, which could also turn a test whose fault dip was
  out of reach into an invalid one (#823).
- `dycov excel2inputs` keeps the curves already in the folder it writes to when the workbook names
  that same folder for them, where it stopped with a SameFileError (#838).
- A file of your report templates that the pages of several PCS share, such as `commonz3.tex`,
  replaces the packaged one in the whole report from the directory of any of those PCS: it
  applied only when its PCS prepared its pages last, which changed from run to run. When the
  directories of several PCS hold different copies of it, the report takes the one of the first
  PCS by name, and the log says so (#892).
- The lines the log writes once a test is over, while the report of its PCS is prepared, the
  next PCS is loaded or the summary of the run is written, no longer carry the label of that
  test (#825).
- The shared page of the Fiche I16.2 gives the value of the step of the high-impedance faults,
  the dip their search aims at, which its column left empty (#833).
- A `reference_step_size` the tool rejects no longer ends the run without summary or report: the
  log names the file and line that define it, and the figures of its test show their default
  time range. A PCS whose report cannot be prepared leaves the PDF without its pages, where it
  ended the whole run, summary included, with `Error during verification: 'producer'` (#824).
- A boolean of the producer's PAR is read as Dynawo reads it, true only when written exactly
  `true`: the control flags of the WECC models, `ConverterLVControl`, `PPCLocal` and the
  switch-off signals of a line, written `TRUE` or `True`, or a switch-off signal with spaces, ran
  as false in Dynawo while DyCoV took them as true, and chose a control mode, a voltage droop or a
  topology the simulation did not have. The log names any such value and its set (#837).
- The appendix of the report draws the illustration of the step-response characteristics,
  where it showed the placeholder of a missing figure (#891).
- The RoCoF tests of `PCS_RTE-IGFM4` run the four frequency profiles at a short-circuit ratio of
  2 first, `S_Rocof1`–`4`, and of 10 next, `S_Rocof5`–`8`, as Fiche I18 and the reference
  envelopes of RTE do: they ran them the other way round (#906).
- The retry warnings and the failure message quote the whole of the first error Dynawo logged,
  where they quoted its first line alone: of an assertion of a model that is violated, which the
  newer Dynawo builds write on two lines, they said that it was violated and not which one (#913).
- A Grid Forming PCS of your own that leaves out `PminMOISTunnel` takes the opposite of its
  `PmaxMOISTunnel` (−0.95 when it sets neither), as the PCS of the tool that set them do, where it
  took 0.95: the envelopes of its SCR jumps, RoCoF tests and phase jumps of `calculator =
  PhaseJump` no longer stay at 0.95 pu where the power is below it (#774).
- The currents at Node2 of a unit are zero where its voltage is within 2e-4 pu of zero, the
  tolerance of a dip, as those at the connection point are. A bolted fault takes there the
  terminal of a unit that has no transformer, or that blocks its current and so leaves its
  transformer no drop, and the six decimals of the curves Dynawo writes leave its powers and
  voltage no digits to divide: the currents of the Grid Forming example `BESS/GridFormingEpri`
  swung between −20 and +40 pu, and it failed its own validation (#916).
- A `--curves-only` run simulates a model whose reference curves are missing, with the definitions
  of the tool, where it stopped asking for them: the curves of an example that has none, as the
  Grid Forming ones, are regenerated on their own, and the regeneration no longer writes the index
  of the curves for its run to start (#912).

## 1.3.0 — 2026-10-29

### Built on Dynawo 2.0.0

This release ships and requires Dynawo 2.0.0. The previous one shipped a Dynawo 1.8.0 nightly in
which the voltage ride-through protection described below did not exist. The Dynawo models
themselves changed, so a producer model prepared for the previous release does not load unchanged.

The simplest way through is to update the workbook and regenerate the model with
`dycov excel2inputs`.
Editing the DYD and the PAR by hand works too, and the four points below are what has to end up in
them either way.

#### WECC models: the voltage ride-through protection is now mandatory

Every WECC model — photovoltaic, wind and storage — now embeds a protection that watches the
unit's voltage and opens its breaker. It brings eight parameters with it, none of which has a
default value, so each generating unit's parameter set has to declare them:

    lhvrt_UUnderPu            the voltage below which the low-voltage side arms
    lhvrt_UOverPu             the voltage above which the high-voltage side arms
    lhvrt_tLagAction          the delay between the decision and the breaker opening
    lhvrt_tUFilt              the time constant of the voltage measurement filter
    lhvrt_TablesFile          the file holding the two capability curves
    lhvrt_TabletUunderUfilt   the name of the low-voltage curve in that file
    lhvrt_TabletUoverUfilt    the name of the high-voltage curve in that file
    lhvrt_TablesOnFile        true

The file `lhvrt_TablesFile` names has to sit beside the producer model's DYD and PAR, and holds the
two capability curves — the time the unit may stay connected against the voltage the protection
watches. Without the parameters the run stops at once with a missing-parameter error; without the
file it does not start at all.

The curves the examples carry are those of the French grid code, and they allow 100 s anywhere
inside the normal voltage band. That is deliberate: the counter the protection compares against the
curve does not reset when the voltage comes back into that band, so the time allowed there has to
outlast the simulation — otherwise a unit that rode the fault through is disconnected once the
counter reaches the allowance. The behaviour has been reported to the Dynawo team; see issue #606.

#### IEC wind turbines, zone 1: the low-voltage transformer moved

`WT_ResPu`, `WT_XesPu`, `WT_GesPu` and `WT_BesPu` are computed by the model now and can no longer
be set: remove them. The low-voltage transformer is declared instead as `WT_RLvTrPu`, `WT_XLvTrPu`,
`WT_GLvTrPu` and `WT_BLvTrPu`. `WT_ConverterLVControl` has lost its default value and has to be
given one.

#### IEC wind power plants of 2020: a lead-lag per communication

The plant controller of `IECWPP4ACurrentSource2020` and `IECWPP4BCurrentSource2020` delays each of
its three communications — the measurements, the setpoints it sends to the turbines and the
external references — through a lead-lag of its own. `WPP_tLead` and `WPP_tLag` are gone, replaced
by `WPP_tLeadM`/`WPP_tLagM`, `WPP_tLeadPD`/`WPP_tLagPD` and `WPP_tLeadRef`/`WPP_tLagRef`, none of
which has a default value. Giving the three pairs the values the old one had leaves the model as it
was, and that is what Dynawo's own migration does: ticket 4237 of `sbin/updateXML`, which has to be
run on its own, with `--tickets 4237` (see below).

In the IEC workbook the six parameters take the place of the two of the `LinearCommunication_2020`
table, in the `Mesures de parc` sheet. A workbook made with the previous template generates a model
Dynawo refuses: copy the table from `workbooks/Producer_IEC.xlsx`, or start again from that
template.

#### WECC workbooks: a new sheet

The WECC template gained a `Protection de tension` sheet, holding the parameters the producer
chooses and the points of its two capability curves, and a row for it in `Général`. The name of the
table file and the flag that says the curves are read from one are not among them: the generator
writes both. What the sheet says about the curves, beside its Commentaire label, heads the table
file as a comment. A workbook made with the previous template has no such sheet, and `excel2inputs`
will generate a model Dynawo refuses: copy the sheet from `workbooks/Producer_WECC.xlsx`, or start
again from that template.

#### What Dynawo's own migration scripts can and cannot do

`<dynawo>/sbin/updateXML` carries the migrations Dynawo applies to input files, and they do not
cover this upgrade on their own:

- asked to migrate from 1.8.0 to 2.0.0, the updater runs only the three migrations numbered
  `2.0.0.x`, the last of which is the ticket 4237 above. The first of them, ticket 4244, stops with
  an `AttributeError` on any WECC or IEC model, so on those the chain never gets that far. Every
  other migration that matters here is numbered `1.8.0.x` and so belongs to 1.8.0;
- the chain that does contain them — `--origin 1.7.0 --version 1.8.0` — stops with a `NameError`
  in the script that adds the protection's parameters (Dynawo issue 4278), before the rest of the
  chain has run;
- none of them writes the capability-curve file, which has to be supplied by hand whichever route
  is taken.

### The magnitudes of `Producer.ini` lose their `_at_PDR` suffix

The magnitudes a producer declares — `p_max_injection`, `p_max_consumption`, `p_min_injection`,
`p_min_consumption`, `u_nom`, `q_max` and `q_min` — no longer carry the `_at_PDR` suffix: each one
holds at the point of the zone it describes, the internal node in zone 1 and the PDR in zone 3. A
`Producer.ini` that still uses the previous names stops the run with an error naming the key.

`dycov migrate_inputs <inputs>` renames them, in a single file or in every INI under a directory.
Only the names change, so values, comments and layout stay as they are, and `--dry-run` reports
what it would rename without writing. Inputs generated from a workbook with `dycov excel2inputs`
already use the new names.

### The revision of the DTR a run validates against

A run validates against a revision of the DTR, named after the date of the edition that carries
it. The `[DTR]` section of the configuration chooses it with `current`, and
`dycov --dtr <YYYYMMDD> <command>` overrides it for one execution; a revision the tool does not
implement stops the run. The report, the summary of the log and every `results.json` state the
revision used. A PCS measured with criteria the user changed in the configuration is marked in the
summary, with the options changed, because its verdict is then not a conformity check.

Two revisions are implemented: `20240215`, the base the catalogue of the tool holds, and
`20260723`, which carries revision 3.6 of article 8.3.3, in force since 04/05/2026. A run that
names none follows `20260723`, so some verdicts differ from those of the previous release:

- the fiche I5 adds a transient impedant three-phase fault, and so does the fiche I16 zone 3;
- the voltage dips of the fiches I6 and I16 zone 3 start at Un;
- the voltage swell of the fiches I7 and I16 zone 3 is run at Q = 0 and from Un, in place of its
  operating points at Qmax and Qmin (in injection and in consumption for a storage unit);
- the reaction time is reported without a verdict;
- at 110 kV and above, a unit that does not store energy is of type D from 30 MW instead of from
  any power.

`dycov --dtr 20240215` measures against the revision of 15/02/2024, with the corrections of the
next section.

### The values of the DTR of 15/02/2024

The revision of 15/02/2024, which carries revision 3.3 of article 8.3.3, is the base of the
catalogue the tool ships: every later revision enters as a delta over it, and
`docs/design/DTR_revisions.md` says how.

Several values did not match that revision, or any other one. They are corrected, so a test that
reads one of them may now give another verdict:

- The voltage profiles of the fiches I6, I7 and I16 zone 3 recover at the instants of the DTR.
  The profile of a dip at HTB2 held 1.15 s where the DTR gives 1.50 s, the dip of a storage unit
  in consumption held 2.15 s, and the dip at HTB3 of a synchronous unit held 1.30 s.
- The two voltage tables of the fiche I16 zone 3 take their levels from the description of the
  test, so the profile a report draws is the profile the simulation applies. They held the levels
  of another technology.
- The reports of the fiche I16 zone 1 state the voltage of the test as Un. Zone 1 has no Udim:
  the DTR fixes the dimensioning voltage at the connection point, which is the point of zone 3.
- The reports of the fiche I16 zone 1 of a storage unit state a negative power for the four tests
  in which Table 1 gives one, so the report and the simulation agree.

The voltage gabarit of a test now follows the category A, B, C or D of the unit, which is what
the DTR says. The tool read it from the connection voltage alone, which gave the right profile
only while the level decided the category. A unit above 75 MW at 63 or 90 kV is type D and used
to take the profile of the types B and C; it now takes the one of its own category. The tool
reads the category from the connection voltage and the maximum power at injection, and the
powers that separate the categories are options of `[GridCode]`, so a revision of the DTR that
moves them changes a value and not the code. One value stays with the voltage level, because
the DTR gives it that way: the clearing time of the fault of the fiches I4, I5 and I16 zone 3.

The time limits of the checks of the fiches are options of `[GridCode]`, as the error
thresholds already were. A limit of `none` makes a check report its value and give no verdict.
A user who has to validate against another revision changes a value in the configuration
instead of waiting for a release.

One value belongs to no revision: the residual voltage of a gabarit of a type D is 1e-3 and not
the 0.00 of the DTR, because not every model converges with a voltage of exactly zero.

### The curves of a unit are named after the nodes of the DTR

Node2 is the converter terminal, between the unit and its transformer, and the controlled node
is the one the control of the converter measures, Node1 or Node2. The curves of a generating
unit take those names:

| Previous name                           | Name now                                 |
| --------------------------------------- | ---------------------------------------- |
| `<unit>_GEN_VoltageInjTerminal`         | `<unit>_GEN_VoltageNode2`                |
| `<unit>_GEN_ActiveCurrentInjTerminal`   | `<unit>_GEN_ActiveCurrentNode2`          |
| `<unit>_GEN_ReactiveCurrentInjTerminal` | `<unit>_GEN_ReactiveCurrentNode2`        |
| `<unit>_GEN_ActivePowerControlledPu`    | `<unit>_GEN_ActivePowerControlledNode`   |
| `<unit>_GEN_ReactivePowerControlledPu`  | `<unit>_GEN_ReactivePowerControlledNode` |

The results, the reports, the dictionaries the tool scaffolds and the example workbooks use the
new names. A dictionary of curves written with the previous ones is still read as it is, and so
is a curve file whose columns carry them.

The keys of the Dynawo dictionaries change the same way. A configuration that lists its own
`[CurvesVariables]` has to list them by their new names — `ActivePowerNode2`,
`ReactivePowerNode2`, `VoltageNode2`, `VoltageNode2Re`, `VoltageNode2Im`, `CurrentNode2Re`,
`CurrentNode2Im`, `ActivePowerControlledNode`, `ReactivePowerControlledNode` — because a name the
dictionaries do not know asks Dynawo for nothing. In the dictionary of a unit model,
`MagnitudeControlledByAVRPu` becomes `VoltageControlledNode`, and the operating point at the PCC
and `PPCLocal` are gone: they belong to the plant controller. The tool wrote that operating point
into the PAR of a unit, where Dynawo ignored it. The storage unit's `VoltageControlledNode` names
`BESS_reecC_UPu`: it named a variable the model does not have.

The IEC wind turbines of zone 1 are now measured at Node2 itself. Their voltage and powers were
read on the grid side of their low-voltage transformer, which is Node1 when that transformer is
inside the unit model (`WT_ConverterLVControl = false`). Their models give no powers at Node2, so
the tool computes them from the voltage and the current there. In the IEC plant models of zone 3
the Node2 curves are still read on the grid side of that transformer.

### The on-site tests of the Fiche F16

`PCS_RTE-F16z3` validates the model of zone 3 against the records of the commissioning tests at
the PDR, the second phase of the validation after the fiche I16. The fiche fixes no test of its
own, so the PCS ships without any, and the producer declares the tests it recorded in an
`F16Description.ini` delivered with the reference curves. The tool leaves a template of that file
among the templates of the user. Only the operating conditions whose records are delivered are
run, with the error thresholds of the fiche (`thr_FT_reftrack_*` in `[GridCode]`), and the
workbook gives the minimum powers of the tests. `docs/tutorials/f16_declaring_recorded_tests.md`
walks through a declaration.

A producer validated against F16 alone delivers its `Zone3/` model: `Zone1/` is required only
when a PCS of zone 1 is validated.

### Running the tool

- `--curves-only`, on `validate` and `performance` with a model, runs the simulations and keeps
  their curves without the checks, the figures or the report.
- Each execution writes its own log, `dycov_run.log`, at the root of its results.
- The working directory of a run is created next to its output directory instead of in the
  current one, so the directory that holds the output has to be writable.
- Dynawo logs at the level of `[Dynawo] log_level`, `WARN` by default and `DEBUG` when DyCoV runs
  in debug, instead of one line per time step.
- The log says how long each test took and how it ended, and each retry of the solver says what
  it changed and why the previous attempt failed.

### The curves of the examples ship with the release

The reference and producer curves of the examples are no longer in the repository: each release
publishes them as its `dycov_examples.zip` asset, which the installer and the image already carry.
A clone of the sources has the examples without their curves, and
`tools/scripts/fetch_example_curves.sh` brings in those of the release the clone descends from.

### Fixed

- The maximum power declared for an IEC plant is checked against its model's, as for WECC, and a
  declaration above it now stops the run: the check read a parameter IEC models lack (#649).
- IEC plants whose controller measures at the PCC start in steady state, and no longer from a
  phase of 0 there whatever the operating point (#649).
- The tool computes the starting point of a tap changer with the ratio its starting tap gives,
  the one Dynawo simulates, and no longer with the one the PAR states, which Dynawo ignores (#649).
- Islanding simulations run again: the `DYNModelOmegaRef` connectors are written with the names
  Dynawo 2.0.0 expects (#606).
- The WECC examples simulate every test again when several run at once: their plant controller no
  longer has a voltage deadband, on whose edge the WECCVoltageSource4 swell kept the solver (#626).
- The IEC 2020 examples simulate again: their plant controller declares the three lead-lag pairs
  Dynawo 2.0.0 asks for (#633).
- The report of a setpoint tracking test whose event lasts gives the thresholds of the event
  window under its own column, and those of the window after it under theirs (#657).
