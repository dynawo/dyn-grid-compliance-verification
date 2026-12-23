# DyCoV architecture map

Concise pointer map of the Dynawo simulation subsystem — file paths + one line per component.
Kept dense-but-short so it can be `@`-imported from `CLAUDE.md` without bloating context.

## CLI execution flow (current, authoritative backend)

```
DynawoCurves.obtain_simulated_curve()          orchestrator/curves.py
  └─ ModelSetup.complete_model()               orchestrator/model_setup.py       (writes .jobs/.par/.dyd/.crv/solvers.par)
  └─ [bisection, optional]                      orchestrator/bisection.py         (HIZ / bolted / CCT)
  └─ DynawoCurves.__execute_simulation()        orchestrator/curves.py
       └─ SolverRetryStrategy.run()             runtime/retry_strategy.py         (up to 4 retries; reads the curves of each attempt)
            └─ DynawoSimulator.run_base()       runtime/dynawo_simulator.py       ← THE backend seam
            │    └─ run_dynawo_process()        runtime/_process.py              subprocess: [launcher, "jobs", "TSOModel.jobs"]
            └─ read_simulated_curves()          runtime/_curves.py                post-process outputs/curves/curves.csv
```

The seam only runs Dynawo and reports what it did:
`DynawoResult(succeeded, log, timeline_error, curves_file, sim_time)` (defined in
`runtime/dynawo_simulator.py`), `succeeded` being Dynawo's own verdict within the time limit and
`curves_file` the curves Dynawo wrote. `run_simple()` is the retry-less variant used by CCT bisection.
What the curves mean is read outside it: each attempt of the retry strategy, once Dynawo ended it
well, reads them with `read_simulated_curves` (`create_curves` + `find_divergence`) and becomes a
`SimulationAttempt(dynawo, curves, divergence)` (`runtime/retry_strategy.py`), `usable` when Dynawo
succeeded and nothing diverged. `find_divergence` bounds the voltages, powers and currents of the
PDR and of the units — not those of the loads and machines of the network, which may reach any
magnitude in the base of the producer — by `[Dynawo] divergence_voltage_limit` /
`divergence_power_limit` and catches a value that is not finite; a diverged attempt is retried,
and the fault searches see it as a failed step (`SimulateOutcome.succeeded` is `usable`). The CCT
search does not post-process the curves and keeps its own test on the internal angles.
`timeline_error` carries the first error Dynawo logged, stripped of its timestamp and level and with
the lines it continues on joined to it, up to the next entry of the log (`find_timeline_error`,
`runtime/_process.py`), so the retry message and the failure warning quote what Dynawo said instead of
the fact that it said something; a run that reports nothing leaves no log file, which is the ordinary
case and not worth a warning.

## Input file generation (io/)

All extend `FileVariables` (`io/file_variables.py`); fill template placeholders then dump to disk:
- `JobsFile` (`io/jobs.py`) — solver_lib/solver_id/producer_dyd/dynawo_log_level → `TSOModel.jobs`;
  the log level is `[Dynawo] log_level` (default `WARN`), raised to `DEBUG` when DyCoV runs in debug
- `ParFile` (`io/par.py`) — line/gen init + event params → `TSOModel.par`
- `DydFile` (`io/dyd.py`) — dynamic model → `TSOModel.dyd`
- `SolversFile` (`io/solvers.py`) — solver tuning → `solvers.par`
- `TableFile` (`io/table.py`)
- `crv.create_curves_file()` (`io/crv.py`) — builds `TSOModel.crv` + returns `curves_dict` (tool var ↔ Dynawo curve id)
- `omega_file.complete_omega()` (`files/omega_file.py`) — connects the units to the Omega model and fills the event
  it applies itself (the `Ramp` of the frequency test: `{{event_start}}`, `{{event_duration}}`, `{{event_step_value}}`)

Templates live in `src/dycov/model_lib/`; DyCoV **copies templates and fills placeholders** — it does NOT
build network structure dynamically.

**Dynawo version coupling** (DyCoV targets the 2.0.0 nightly of Dynawo's master at `be2ceb7`, the
build the release ships, which `installers/RELEASING.md` names and `prepare_release.sh` checks:
its version, `DYNAWO_BUILD`, and its names, with the tests below): DyCoV writes model names Dynawo owns in three
places — the dictionaries (`curves/dynawo/dictionary/*.ini`, every parameter and variable DyCoV
reads or writes; `tests/dycov/curves/dynawo/dictionary` checks that each names a variable or a
parameter that is not read-only, which Dynawo ignores in a PAR, in the model descriptors of the
installation `DYNAWOPATH` or the `dynawo.sh` on the PATH points to, and is skipped without one; a
tap changer's starting ratio is derived from its starting tap, as Dynawo does; the IEC models
give the powers and the voltage at Node2 on terminal 1 of their `elecSystem`, the one their
generator system feeds, dynawo/dynawo#4282, which no stable Dynawo has), the TSO and Omega
templates (`model_lib/`, whose parameter sets the same tests check against the descriptor of the
model each set is for) and `files/omega_file.py` (the `DYNModelOmegaRef` connectors, `omega_grp_<n>_` /
`omegaRef_grp_<n>_` / `running_grp_<n>_`: 2.0.0 drops the `_value` suffix and keeps the `_` that
marks the array index, as Dynawo's own examples spell them). The rest of the names are the
producer's, in its DYD and PAR, and a model written for an older Dynawo is migrated with the
scripts Dynawo ships (`sbin/updateXML`), which are also the authoritative list of what a build
changed. One such change Dynawo would run without a word: the plant controller REPC-A takes
`FDbd1Pu` with its sign since dynawo/dynawo#3708, besides `RefFlag` as an integer and `VFrz` as
`VFrzPu`, so `sanity_checks/plant_controller_checks.py` stops on a set written the old way,
from `model_parameters.append_generator` and from `excel2inputs` on the REPC parameters, by
the `RefFlag`, `FDbd1Pu` and `VFrzPu` the dictionaries name for each REPC-A model. The WECC
voltage ride-through protection is producer data like any other: Dynawo gives its eight
`lhvrt_*` parameters no default, so the unit's set declares them, from the `Protection de
tension` block of the workbook. Dynawo keeps that protection in a submodel of its
own, so its parameters take the `lhvrt_` prefix and not the model's — which is what
`[Block-Prefixes]` of `excel/dictionary/excel_names.ini` says and `excel/par/control.py` applies.
Its two capability curves are points of that same sheet: `excel/protection.py` writes them as the
table file `lhvrt_TablesFile` names, next to the PAR, and `manage_files._copy_producer_tables`
copies the producer's table files into the working directory with its DYD and PAR.

**Config value definitions** (any multiplier-based `PCSDescription.ini` value): resolved data-driven,
not per-key. `value_registry.unit_characteristics(producer, u_dim)` is the single registry of base
magnitudes (`Pmax`/`PmaxInjection`/`PmaxConsumption`/`Qmax`/`Qmin`/`Snom`/`Udim`/`Unom=1.0`/`line_XPu`,
powers in s_nref pu, voltage in Unom pu; plus `Xeff` (the PCS's own `Xeff`, which
`ModelSetup._fixed_x_eff` hands `complete_unit_characteristics`, else `[GFM Parameters]` of the
producer) and
`Xgrid` (the `1/SCR` of the OC or its line's reactance), in pu of the Pn of the test, only when known);
`resolve_value_definition(defn, chars, sign, origin)` evaluates `[±mult*]Name`|`[±mult*](Name+Name)`
|numeric against it; `origin=(section, key)` makes a rejected definition name its config file+line
(`config.describe_option`). Every
non-GFM value read pulls from that one registry: `_get_pdr` + `_complete_loads` (`model_setup.py`; loads
resolve voltage against a kV variant then ÷u_nom), the voltage of `Zcc` (`_zcc_voltage`,
`[GridCode] zcc_voltage`, which a revision of the DTR sets),
`ProducerCurves.get_unit_characteristics`/`obtain_value` (`curves.py`, backing `setpoint_step_value`
and the `{{step_event_*}}` TSO placeholders), and the report
`reference_step_size` scaling (`figure.py`; `report.py` overrides `Unom`→kV). Adding a base = adding a
registry entry. `obtain_value` only resolves definitions that reference a magnitude (a `*`, or a
possibly signed registry name); anything else is a Dynawo parameter value passed through verbatim.
A definition rejected while a test is simulated ends that test as `Invalid test`, since
`obtain_simulated_curve` turns only `SimulationOutcomeError` (the bisection outcomes,
`model/parameters.py`) into a failed `SimulationResult` and the rest reaches `Benchmark.validate`.
`reference_step_size` is read by the report alone, and a rejected one leaves the figures of its
test at their default time range (`figure._graph_scale`). A PCS whose execution
aborts returns no results, and `report._get_reports` leaves its pages out of the PDF.
Out of scope: GFM (own parsing of `mult*(Xeff+Xgrid)`, `extract_defined_value` for p0/q0)
and `line_XPu` (DTR reactance-table base `a`/`b`). `line_XFaultPu` resolves against the registry
plus `XFaultPu`, the reactance the DTR gives the impedant three-phase fault
(`generator_variables.calculate_fault_xpu`, at the Pmax of the test); without it the fault of
`Fault_4Lines_InfBus` is bolted.

**Storage of types C and D (I16.2)**: the revision `20260723` splits the Fiche I16 of a storage
installation into I16.1 for type B, the base fiche with what its delta writes (in Zone 3 alone), and
I16.2 for types C and D, a version `Type<categories>.ini` in the directory of the delta of each PCS
(`revisions/20260723/PCS/model/BESS/PCS_RTE-I16z{1,3}/TypeCD.ini`, its templates in the mirrored
`reports/`); the base revision has none, I18 not existing. `Pcs` picks it by the category of the
installation (`ModelProducer.get_installation_category`: `get_generator_category` on the Zone 3 INI,
whatever zone runs; `pcs_layers.version_for_category`), and `load_pcs_config` reads it into the
delta layer after the delta, which it patches key by key. A version may withdraw a fiche instead:
the revision asks the Fiche I5 of storage of type B alone (#743), so the `TypeCD.ini` of the
performance `PCS_RTE-I5` of BESS lists its benchmarks as `none`, a performance verification reads
the category of each producer from the INI of its name
(`ModelProducer.get_installation_category`), and `Pcs.why_no_test` gives the log the reason.
The layers of a PCS are found by `model/pcs_layers.py`, which `Pcs` prepares them with and which
lists the tests a PCS runs for a category without preparing it (`tests_it_runs`, which puts back
the layers loaded before): the `CurvesFiles.ini` generated for empty reference curves asks for
those, the Fiche I16.2 for a storage of type C or D.
Zone 1 of TypeCD runs the setpoint steps on SCR 2 and
the tests of the Fiche I18 under their scenario names (`S_VolAngStep*`, `S_VolAmpStep*`,
`S_SCRup1/down1`, `S_Rocof*`, `S_Fault4-6`), whose shared settings are the `I18*` aliases of the
`config_aliases.ini` of the delta, and compares the curves of I16.1, those of #340 (P and Q at
the controlled node, Ip and Iq at Node2, #813), whose figures its shared page draws with the
`commonz1.tex` macros. Their events: the default
`TableInfiniteBus.txt` of `GridVWDisturbance_1Line_InfBusFromTab` (`TableFile`: `grid_phase_jump`,
`grid_voltage_step`, `grid_frequency0`/`grid_rocof` on the `OmegaRefPu` of the bus, which the
`InfiniteBus` Omega model hands the units, after a pre-event ramp to the initial frequency), and
`SCRStepUp/Down_2Lines_InfBus`, a parallel line sized by `switched_SCR`
(`ModelSetup._get_switched_line`) that a `BooleanTable` (`TableSwitchedLine.txt`) holds open until
it closes (`line_SwitchOffSignal20 = true`, skipped by `get_line_values`) or an event opens. An OC
that names its `optional_operating_point` (every I18 test but OC2/OC3) runs only when the
`run_<point>` key of its PCS is true, shipped empty so that setting it is no norm option
(`Benchmark.__is_run`). Criterion 5 tracks the `tracked_magnitude` an OC names
(`ModelValidator.__tracked_magnitude`,
`compared_curves.setpoint_label` taking a label) when its event steps no setpoint, and both its
tracking errors and its step-response indicators are measured against the step of the reference
response (`ModelValidator.__response_step`, `common.get_response_step`: its change, or the peak of
a transient an OC marks `transient_response`, whose overshoot `get_overshoot` and reaction and
rise times `get_reached_time` take towards that peak). Every page of the TypeCD Zone 1 report is the shared
`report.I16z1.TypeCD.Test.tex`, which prints the conditions of the test from its description
(`report/tables/conditions.py`). The Grid Forming converters of Dynawo the tool supports
(`GridFormingConverterDroopControl`, `GridFormingEpri`, family `GFM` in `Storage.ini`) state in the
dictionary flags no parameter holds (`ConverterLVControl = false`,
`SetpointsBehindTransformer = true` for the droop one, `translator.get_stated_flag`): the start
value of a stepped setpoint is then the one behind its transformer (`GenParams.reference_impedance`,
`ModelSetup._reference_operating_point`), and that point is the node it controls
(`GenParams.controls_internal_node2`, which `ModelProducer.controls_internal_node2` reads, while
`ConverterLVControl` alone tells the topology checks whether an external transformer is expected).
The droop one keeps that transformer inside, so its Node2 and controlled-node curves are read at
its filter capacitor: powers in the base of the unit (`PowersInUnitBase = true`, which
`_unit_power_base` reads, so `_rebase` takes them from there to SNom in one step) and the
voltage on the d/q axes of the converter (`VoltageNode2Re/Im`,
a complex pair as any other, whose modulus is that of Node2). The EPRI one has no `NetworkFrequencyReference`, which
`omega_file` then leaves unconnected: for a unit without it, `TableFile` turns the `TableUPhase` of
the infinite bus with the frequency of `TableOmegaRefPu` (the I16.2 RoCoF), while the Omega-model
events (Zone 3 frequency ramp, islanding) do not reach it. The active power of the I18 OCs is in
pu of Pn, the maximum active power of Zone 1 (`Pmax`). The examples `BESS/GridFormingDroop` and
`BESS/GridFormingEpri` are type C installations: a Dynawo GFM converter in Zone 1 and a WECC plant
of 40 MW at 225 kV in Zone 3, because neither GFM model rides through every test of Zone 3 (the
droop one loses synchronism in the dips); `BESS/WECC`, of 15 MW, is a type B one.

**Voltage setpoint steps of Zone 1** are tracked at the node the unit controls, the curve their
figure draws the setpoint over: the voltage at InternalNode2 for a unit that controls it
(`compared_curves.tracked_on`, from `ModelValidator`), the one at InternalNode1 otherwise, in
I16.1 and I16.2 alike; their errors stay relative to the step of the setpoint.

**Declared tests (F16)**: the DTR Fiche F16 fixes no test and applies to Zone 3 only, so
`PCS_RTE-F16z3` ships with an empty `[PCS-Benchmarks]` and, next to it, the `F16Description.ini`
template of the declaration, which `core/initialization.py` copies under that same name into the
user's templates (`_copy_pcs_to_declare`, never over a copy already there); a PCS that declares no benchmark is skipped by `_validate_pcs`. The producer declares
the recorded tests in `<ReferenceCurves>/F16Description.ini`, which `Pcs` takes as the user PCS
description of the PCS the file names in its `[PCS-Benchmarks]` (`pcs_layers.description_declaring`,
in place of the one in the configuration directory), so `cfg.py` keeps its six layers. Every
declared test is rendered with the shared `report.F16z3.DeclaredTest.tex`: `_pcs_replace` writes
one `report.<pcs>.<bm>.<oc>.tex` per operating condition and hands the template its maps without the
`PCS…` suffix (`rm`, `thm`, `tem`…) plus `benchmark`/`operatingcondition`. The F16 error
thresholds are the `thr_FT_reftrack_*` family of `[GridCode]`: a PCS names the family it applies
with `setpoint_tracking_thresholds = FT` in its section, and `get_setpoint_tracking_threshold_values`
reads `thr_<family>_reftrack_*`, the I16 table when the PCS names none. The `is_field_measurements`
flag of the curves plays no part here: I16 keeps its single table whatever the reference is.
Every operating condition the declaration names runs, recorded or not: one without its record
ends as missing its reference curves. The Zone 1 model is
what the PCS of zone 1 validate: `ValidationParameters` tells `ModelProducer` whether it is
required (`_requires_zone1`: any run not limited by `-p` to one zone-3 PCS), and
`check_validation_model` / `check_validation_curves` demand `Zone1/` only then, so a producer
in FON delivers `Zone3/` alone for F16. The declaration may be
of any Zone 3 kind of test; a dip or a swell needs the voltage table the simulation copies from
the shipped PCS directory (`curves_factory.py`), so `PCS_RTE-F16z3` ships the
`GridVoltageDip/` and `GridVoltageSwell/` tables of I16z3 and those two benchmarks keep their
names.

## Numerical layer (mutated many times, persisted to disk)

- **Retry** (`runtime/retry_strategy.py`): `run()` walks the remedies `_remedies()` yields —
  `_reduce_min_step` → `_increase_accuracy` → `_add_parameters_small_networks` → `_flip_solver`
  (SIM↔IDA) — and each one applies its change **and returns what it changed**, which `run()` quotes in
  the retry warning along with the attempt number and why the previous attempt failed. It stops at
  once when that error is one in the inputs of the models (`rejects_inputs`: raised by the Dynawo
  layers that read, compile and parameterise the PAR and DYD, a parameter missing from a PAR, a variable
  missing from a model or a file missing from the disk):
  no remedy settles it. `SimulateOutcome.rejected_inputs` carries it to the bolted and HiZ searches,
  which stop there and leave the failure to the test's own simulation. Persists via
  `replace_placeholders.modify_par_file` / `add_parameters` (`solvers.par`) and `modify_jobs_file` (`TSOModel.jobs`).
  The `SolverParams` dataclass (`runtime/run_types.py`) is **the** solver state, not a copy of it:
  `__reset_solver` builds it per OC and `__execute_simulation` hands that same object to `run()`, so
  what the retries leave is what `get_solver()` reports. Its `added_parameters` holds what
  `_add_parameters_small_networks` wrote into the set of the solver in use, cleared on a flip because
  the job then reads the other set.
- **Bisection** (`orchestrator/bisection.py`): `find_hiz_fault`, `find_bolted_fault`, `find_cct`.
  Per-iteration isolated working dir via `_isolated_copy`: a subdirectory of the OC working dir, cloned
  without its curves like the CCT's (`manage_files.clone_as_subdirectory`), never the system temp dir.
  Mutates fault R/X/duration in `TSOModel.par` via `replace_placeholders.fault_par_file` / `fault_time`.
  CCT reads `curves/curves.csv` directly.
  Each step of the HiZ and bolted searches is the `simulate_fn` `DynawoCurves` hands them,
  `__simulate_fault_search_step`: in its copy it switches the JOBS to `[Dynawo]
  fault_search_solver_lib` (SIM) and stops it `fault_search_time_after_clearing` after the fault
  ends (after it starts, for a permanent one), then runs the retry strategy as any simulation. A
  step that solver cannot simulate is simulated again on the solver of the test, `solver_lib`,
  with a retry strategy of its own. Only the copy's JOBS changes, so the test's own simulation
  runs to its full length, and `reset_solver_fn` puts back the configured solver parameters after
  each step. HiZ: once a step has given a dip, a step that fails moves neither bound, since it
  says nothing of the dip; the next one is tried beside it, on either side in turn (`_hiz_step`),
  and five failures in a row end the search. Those retries run without the switch of solver that
  ends the usual ones, which the repeat on `solver_lib` makes needless. A HiZ search that ends without its dip on SIM is run again on `solver_lib`
  (`DynawoCurves.__find_hiz_fault`): SIM may give the dip of a model in jumps the target falls
  between, as WECC4B's permanent fault does.
  `parameter_checks.check_fault_search` rejects both keys at start-up, as `check_solver` does
  `solver_lib`.
  Bolted: searches by bisection for a "sufficient" fault impedance X — one that both converges and
  leaves the residual PDR voltage under an SNom-interpolated threshold (`bolted_fault_*` config keys).
  Starts at `bolted_fault_min_impedance`, resolving the common case in one simulation, and raises X only
  when the simulation fails to converge.

`replace_placeholders.*` (XML/placeholder writers): `src/dycov/files/replace_placeholders.py`.

## Curve post-processing (`runtime/_curves.py`)

`create_curves(variable_translations, input_file, generators, s_nom, s_nref)`: reads `;`-separated
`curves.csv` (`time` first col), applies sign conventions, joins the tool curves `<name>Re`/`<name>Im`
into the complex `<name>` (`_join_complex_parts`, whatever Dynawo variables feed them) + unit scaling.
Frequencies stay in pu of `f_nom`, the unit producer curves arrive in and the checks (`freq_1`, the
I16 ramp) are written in; only a figure declared `in_hz` (`fig_W`, `fig_WRef`) draws them in Hz.
The network frequency is `NetworkFrequencyPu` on both sides: `create_curves` and `ImportedCurves`
copy the first `*_NetworkFrequencyPu` under that name unless the curves already carry it
(`naming.get_network_frequency_curve`), and `fig_WRef` reads that name and nothing else.
Core PCC signals come from the `Measurements` pseudo-model columns (`Measurements_BUS_*`).
The currents at the PDR and at Node2 are their powers over their voltage (`_current`), zero where
that voltage is within `ABS_TOLERANCE_FACTOR * VOLTAGE_DIP_THRESHOLD` (2e-4 pu) of zero: Dynawo
writes its curves with six decimals, and a bolted fault takes the PDR that close, and with it the
terminal of a unit that has no transformer or that blocks its current (no drop in its transformer).
Dynawo drops a request for a variable its model does not have without failing, so
`report_unserved_requests` warns for every `.crv` request absent from `curves.csv`, naming the tool
curves that request feeds.

## Working directory layout

Inputs sit **flat** in the working dir (base-case + producer files are copied in). Dynawo
writes results under the subdir named by `<outputs directory>` in `TSOModel.jobs` (`outputs`),
resolved by `find_output_dir` (`files/simulation_files.py`).

```
working_oc_dir/          TSOModel.{jobs,par,dyd,crv}, solvers.par, Producer.*, Omega.*, CurvesFiles.ini
working_oc_dir/outputs/  logs/ (dynawo.log)  curves/ (curves.csv)  timeLine/  compilation/  finalState/
```

`simulation_inputs.ini` (`files/simulation_files.SIMULATION_INPUTS_FILE`) is written next to the curves
of each test after it runs, by `DynawoCurves.__record_simulation_inputs`: a `[Simulation]` section with the
event, the initial operating point and the solver the run ended with, and a `[Conditions]` section with
what `ModelSetup.conditions_ran_with` resolved (operating point at the bus and its nominal voltage
`u_nom`, in kV, which the report writes every voltage in kV with besides its pu, `SCR` or `Zcc` as
`_get_line` took them, the setpoint step at the bus, the dip a HiZ search aims at or the step of the
grid frequency, `TableFile.grid_events` and the `u_*` stages of a dip or swell table, and the line,
switched-line and fault impedances the TSO PAR holds once the fault search wrote it,
`simulation_files.grid_impedances`). Each key is the PCS option that defines the value, where one
does. A test whose fault search ends in error records none. `Benchmark` puts the same dict
in the results as `ran_with`, which every test page prints next to its solver
(`report/tables/ran_with.py`) and the shared I16.2 page as a value column of its definitions
(`conditions.py`). The anonymizer reads the event from lines naming `sim_t_event_start`/
`fault_duration`, so `[Conditions]` leaves those out, and `connect_event_to`, which `[Simulation]`
holds as `event_connected_to`. `dycov anonymize` rebuilds the
`[Curves-Metadata]` of the dictionaries it generates from it (`curves/anonymizer/sources.py`, which also
accepts the `dycov.log` older results carry); without it every generated curve set declares its event at
t = 0.

The Results tree (`-o` output dir: `<Results>/…/Producer/<PCS>/<benchmark>/<oc>/`) **is** the working dir:
`validation.py` moves it there whole at the end, so nothing is selected or copied. It is created next to
the `-o` (`Parameters`: `<temporal_path>_<user>_*` in its parent, the current dir without one), so that
move is a rename within one filesystem. Alongside the inputs
it holds the post-processed `curves_calculated.csv`, `curves_reference.csv` and `results.json`, and at its
root the `dycov_run.log` of the execution. Between the validation of a test and its report, the
curves the report draws (the filtered ones, not those CSVs) wait in its `curves_set_aside.pkl`
(`manage_files.set_curves_aside`, called by `Benchmark.validate`, which also has the curves
manager let go of its last test), so a PCS holds the curves of no test in memory; the report takes
each back as it draws it (`take_curves_back`), and `_validate_pcs` discards the rest
(`discard_curves_set_aside`) before the tree moves to the `-o`.

`--curves-only` (`validate`, `performance`; `Parameters.is_curves_only`) stops each test once
`has_required_curves` has written its curves: `Benchmark` gives it the outcome of the simulation
(`Compliance.Simulated` or a failure) without running the checks, and `Validation` logs the summary
(`report.log_summary`) without the figures or the PDF. The tree is the same minus `results.json` and the
report, which is all the anonymizer needs; the curve regeneration of the examples runs this way.
It needs no reference curves (`ModelProducer` gets `reference_curves_required=False` from
`ValidationParameters`, and neither checks their index nor demands their directory): a unit without
them is simulated with the tool's own definitions, which is how an example that has none gets its
first ones. The Grid Forming tests of I18 simulated on a model stop at `Simulated` too, and keep
the `results.json` and the figures of their envelopes.

Output naming (`curves/naming.py`): internals use `BusPDR_BUS_*` everywhere, but Zone 1
outputs (saved CSVs, report/figure labels) rename the bus to `InternalNode1` — PDR is
reserved for the real connection point (issue #275). The importer accepts both namings
in Zone 1 reference-curve dictionaries. The curves of a unit are named after the DTR nodes
(`*_GEN_VoltageNode2`, `*_GEN_ActiveCurrentNode2`, `*_GEN_ActivePowerControlledNode`…), and
`naming.from_legacy_name` lets the importer read, in any zone, the names they had before
(`InjTerminal`, `ControlledPu`).

## Grid Forming (`gfm/`)

`dycov generate_gfm_envelopes` is analytical, no Dynawo: `GFMGeneration` (`generator.py`) runs
`Pcs.generate` → `Benchmark.generate` → `OperatingCondition.generate` → `GridForming.generate`
(`gfm.py`), whose calculator (`calculators/`, named by the benchmark `calculator` key) returns the
`P`/`Ip`/`Iq` envelopes (RoCoF bounds `P` unless the PCS names `envelope_magnitude`, which I18
does). The producer INI declares `generator_type` (`gfm/producer.py`, which reads exactly the INI
it is given), which picks the PCS tree: `gfm/BESS` holds the DTR Fiche I18 as one Zone 1 PCS,
`PCS_RTE-I18z1`, which the revision `20260723` adds and so describes in its delta alone
(`templates/revisions/20260723/PCS/gfm/BESS`; its scenarios inherit the settings of their test
from the `*Test` aliases of `config_aliases.ini`, the active power of its OCs and its
`Pmax/PminMOISTunnel` fractions of Pn (`0.95*Pnom`); its PCS fixes `Xeff` 0.27 and `H` 5 whatever the producer
declares, and its `PlantOC1/4/5/6/7` aliases name their `optional_operating_point`, run only on
`run_OC<n>`, as in I16.2), `gfm/PPM` the four PCS agreed before the fiche. Generator and
validation list the PCS of the shipped tree, of the delta and of the user's directory. A declared
`Imax` bounds every envelope (`gfm.py`). `GFMParameters` holds the run (`Parameters` of the CLI,
or the `ValidationParameters`), whose working and output dirs it uses; its powers come from
`[GFM Parameters]`, the PGU, over `[DEFAULT]`, in pu of its `Pnom`, the rated active power the
fiche takes as base (`get_nominal_active_power`; a former `Snom` is read as `Pnom` until the next
release, warned by `check_producer_values` before the PCS are shared out among processes, which
copy what was reported). A test whose envelopes cannot be obtained (missing
`Pnom`, D or H) is `Compliance.InvalidTest`, and a generation that obtains none exits with an
error. Every OC with envelopes writes `results.json`, the description of its envelopes
(magnitude, EMT, event duration, figure parameters) that `outputs.read_envelopes` reads back with
the CSV. `gfm/report.py` writes a page per test (`templates/reports/gfm/report.GFMTest.tex`) and a
section by PCS (`templates/reports/gfm/<tech>/<PCS>`, `prepare_pcs_report`); `create_pdf` compiles
the envelope PDF on the main `report.tex` (`gridforming` drops the Dynawo header and the
step-response appendix). `report.compile_pdf` runs pdflatex three times for both reports: with a
page per test the contents span several pages, and only a third pass numbers them right.

**I18 in the performance**: `Validation` (`validate/validation.py`) adds the PCS of `gfm/BESS` to
those of `performance/BESS` for a storage given its curves, or its model when the model holds
that of the PGU in `Zone1/` (`_GRID_FORMING_UNITS`, `__checks_grid_forming_curves`; without it a
run on a model leaves them out), whose installation is of type C or D (`__takes_grid_forming_tests`,
`get_generator_category` on `[DEFAULT]`), and gives each producer a `GFMParameters` of its own: its
INI (`ModelProducer.get_producer_ini`, which describes the PGU: `[GFM Parameters]` with an optional
`emt`, Pmin from `p_max_consumption`), its curves or its model, and the envelopes of `-g`
(`<dir>/<producer>/` or `<dir>`). `_validate_pcs` sends a GFM PCS to `_check_grid_forming_pcs`,
which generates its tests, turns each `GFMTestReport` into a `Summary` and writes the section for
the tests with `show_report()`, with the criteria the user altered (`[GFM]` is a section of the norm, which
`altered_criteria(grid_forming=True)` names for these tests alone). `GridForming._obtain_envelopes`
checks the values of the unit (`check_producer_values`, which `generate_gfm_envelopes` also runs
once) before each test, so a value no envelope can use makes it `InvalidTest`. On a model,
`GFMParameters.get_model_simulation` gives `gfm/verification/model_curves.Zone1Simulation`, which
`GridForming._check_simulated_curves` calls instead of reading curves: it lays the model out as a
model validation reads it (`Zone1`, the root files as `Zone3`), loads the layers of `PCS_RTE-I16z1`
(Type C/D) with a user layer (`fiche_test`, `_write_test`) that gives the test its I18 operating
point in pu of Pnom, its SCR rebased from Pnom to the Pmax of the unit (in an SCR jump, the weaker
ratio as `SCR` and the stronger as `switched_SCR`, the line the jump closes or opens), its event and a
`[Dynawo] simulation_stop` at the end of the envelopes, no sooner than
`parameter_checks.MIN_SIMULATION_DURATION`, runs `DynawoCurves.obtain_simulated_curve`,
puts the layers back and hands `curves_compliance.check_curves` the unfiltered currents in pu of
Pnom, its event at that of the envelopes (`Simulated` alone with `--curves-only`). The check,
the CSV and `results.json` keep the time of the envelopes; only the figure draws the simulated
curve from before the event too (`_CheckedCurves.simulated`, `outputs._from_before_the_event`),
over the `[Figures] graph_preevent_trange_pct` the Dynawo figures take. The legend says what
each curve is (`Ideal response`, `Envelopes`, `Provided curve` or `Simulated`, by
`simulated_curve`), and the caption of the report page that they are all at Node 1, naming
the curve simulated or provided by `GFMTestReport.simulated`. Without
envelopes nor `[GFM Parameters]` a test is `Compliance.WithoutEnvelopes`; curves missing U, Ip or
Iq, or stopping before the end of the envelope without the unit settled (inside the final band
over the last `[GFM] steady_state_duration`, after the event: `_settled`), are
`WithoutProducerCurves`. `verification/curves_compliance.py` reads the curves through
`CurvesImporter` (Zone 1 naming) and checks them unfiltered, the fiche setting no filter: the
envelope over the time both cover, and the damping of Ip and Iq with
`sigpro/matrix_pencil.py`, the Matrix Pencil method the fiche names, on the curve sampled every
5 ms from 5 ms after the event to the end of the envelope or of the curve. Unlike RTE's
implementation, which fits six poles whatever the curve holds, its pencil parameter is a third of
the samples and it takes only the poles of the modes present: those of the largest singular values
of the pencil down to the last one above `damping_rank_tolerance` of the largest that is
`damping_rank_gap` times the next, and past it while the next drop is steeper so as not to split
the pair of an oscillation shorter than a period (`_order`); noise, rounding and the kink of a
current limit give none. `_oscillates_in` drops the modes whose window holds less than half of their period or that
are below `damping_min_amplitude`, and `results.json` adds the verdict. `report.create_pdf` inputs
`commonz1`/`commonz3` only when they were copied, which a performance verification does not.

## Logging (`logging/`)

`dycov_logging` is one process-wide `DycovLogger`. `init_handlers` (from `core/initialization.py`) keeps
the arguments it was called with, so a pool worker that did not inherit the handlers rebuilds the same
ones through `worker_initializer` — which is what happens from Python 3.14, where `forkserver` is the
default start method on Linux. Such a worker also reads the configuration from the files again, so the
same initializer puts back what the run set up in memory (`config.run_layers()`: the default and user
layers with `--user-config` and run-time `set_value` applied, and the revision delta).
The handlers of `dycov_logging`: the console; the shared, rotating
`~/.config/dycov/log/dycov.log`, which accumulates every run of the user; and the execution log,
`dycov_run.log`, added by `add_run_handler` once the working dir exists and closed by
`close_run_handler` right before that dir is moved to the `-o`. The execution log is a plain
`FileHandler` on purpose: several processes append to it, and a rotation they could interleave would
corrupt it.

`worker_initializer` also traps the end signals in the worker, which a forked one would otherwise
answer with the shutdown of the main process: `_end_worker` stops the Dynawo and LaTeX processes the
worker launched, then unwinds it while it is in the task loop of its pool and exits it at once once it
has left that loop, where an exception would reach the exit handlers it runs. A signal that arrives
as the worker starts to wait, for a task or for the lock of the queue, leaves that wait blocked and the
handler pending, so a thread `signal.set_wakeup_fd` wakes delivers it again until the handler runs.

Every record names the test it belongs to — `set_test_context(pcs, benchmark, oc, producer)`
(`logging/test_context.py`, thread-local) and the `_ContextAdapter` that prefixes it — and only
while the test runs: `Benchmark.validate` clears it as each test ends, and `Pcs.validate` once its
tests are over, aborted or not, so the report, the next PCS and the summary log without one.
`warn_once(logger, message)` reports something that holds for the whole test however many times the
check that spots it runs, forgetting it when the context changes. `Benchmark.validate` opens each
operating condition with `Start (n/N)` and closes it with `Done in Xs -> <compliance>`; in between,
the simulation the curves come from logs `Dynawo ran in Xs`, Dynawo's own time, while every attempt
of the retry strategy, bisection runs included, logs its time at DEBUG.

## Shell completion (CLI)

`cli/cli_parsers.py` is the single source: `shtab.add_argument_to()` adds `--print-completion
<shell>`, and every path argument declares `completion=shtab.FILE|DIRECTORY` through `_add_argument`,
so a new command or option is completed without writing any completion code.
`installers/install_bash_completion.sh` generates the bash script into
`<venv>/share/bash-completion/completions/dycov` and sources it from the venv's `activate`; it is
called by `build_and_install.sh` and `installers/linux_install.sh`. The distribution image generates
it in its `Dockerfile` and loads it from `/etc/profile.d/dycov.sh`.
