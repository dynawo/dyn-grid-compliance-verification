# DyCoV architecture map

Pointer map of the Dynawo simulation subsystem: paths and one line per component, short because
`CLAUDE.md` `@`-imports it.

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

The seam only runs Dynawo and reports `DynawoResult(succeeded, log, timeline_error, curves_file,
sim_time)` (`runtime/dynawo_simulator.py`): `succeeded` = Dynawo's verdict within the time limit,
`curves_file` = the curves it wrote. `run_simple()` = retry-less variant, for the CCT bisection.
- What the curves mean is read outside it: each attempt of the retry strategy that Dynawo ended
  well reads them with `read_simulated_curves`
  (`create_curves` + `find_divergence`) and becomes `SimulationAttempt(dynawo, curves, divergence)`
  (`runtime/retry_strategy.py`); `usable` = succeeded, nothing diverged.
- `find_divergence`: voltages, powers, currents of the PDR and the units (not network loads and
  machines, which may reach any magnitude in the producer base) beyond `[Dynawo]
  divergence_voltage_limit` / `divergence_power_limit`, or non-finite. A diverged attempt is
  retried; fault searches see a failed step (`SimulateOutcome.succeeded` = `usable`). The CCT search
  skips the post-processing and keeps its own test on the internal angles.
- `timeline_error` = first error Dynawo logged, minus timestamp and level (`find_timeline_error`,
  `runtime/_process.py`), so the retry message and the failure warning quote what Dynawo said, not
  merely that it said something. A run that reports
  nothing leaves no log file: the ordinary case, no warning.

## Input file generation (io/)

All extend `FileVariables` (`io/file_variables.py`): fill template placeholders, dump to disk.
- `JobsFile` (`io/jobs.py`) — solver_lib/solver_id/producer_dyd/dynawo_log_level → `TSOModel.jobs`;
  log level = `[Dynawo] log_level` (default `WARN`), raised to `DEBUG` when DyCoV runs in debug
- `ParFile` (`io/par.py`) — line/gen init + event params → `TSOModel.par`
- `DydFile` (`io/dyd.py`) — dynamic model → `TSOModel.dyd`
- `SolversFile` (`io/solvers.py`) — solver tuning → `solvers.par`
- `TableFile` (`io/table.py`)
- `crv.create_curves_file()` (`io/crv.py`) — builds `TSOModel.crv` + returns `curves_dict` (tool var ↔ Dynawo curve id)
- `omega_file.complete_omega()` (`files/omega_file.py`) — connects the units to the Omega model and
  fills the event it applies itself (frequency-test `Ramp`: `{{event_start}}`, `{{event_duration}}`,
  `{{event_step_value}}`)

Templates live in `src/dycov/model_lib/`; DyCoV **copies templates and fills placeholders** — it
does NOT build network structure dynamically.

**Dynawo version coupling** (DyCoV targets 2.0.0). DyCoV writes model names Dynawo owns in:
- the dictionaries (`curves/dynawo/dictionary/*.ini`, every parameter and variable DyCoV reads or
  writes), each checked by `tests/dycov/curves/dynawo/dictionary` against the model descriptors of
  the installation `DYNAWOPATH` or the `dynawo.sh` on the PATH points to (skipped without one): a
  variable, or a parameter that is not read-only (Dynawo ignores those in a PAR). A tap changer's
  starting ratio is derived from its starting tap, as Dynawo does;
- the TSO and Omega templates (`model_lib/`), each parameter set checked by those tests against its
  model's descriptor;
- `files/omega_file.py`: `DYNModelOmegaRef` connectors `omega_grp_<n>_` / `omegaRef_grp_<n>_` /
  `running_grp_<n>_` (2.0.0 drops the `_value` suffix, keeps the `_` marking the array index, as
  Dynawo's examples do).

Other names are the producer's (DYD, PAR); a model for an older Dynawo migrates with the scripts
Dynawo ships (`sbin/updateXML`), also the authoritative list of what a build changed. WECC voltage ride-through
protection = producer data: Dynawo gives its eight `lhvrt_*` parameters no default, so the unit's set
declares them (workbook block `Protection de tension`). Dynawo keeps the protection in a submodel
of its own, so its parameters take the `lhvrt_` prefix, not the model's (`[Block-Prefixes]` of `excel/dictionary/excel_names.ini`, applied by
`excel/par/control.py`). Its two capability curves, points of that sheet, go to the table file
`lhvrt_TablesFile` names, next to the PAR (`excel/protection.py`);
`manage_files._copy_producer_tables` copies producer table files to the working dir with its DYD and
PAR.

**Config value definitions** (any multiplier-based `PCSDescription.ini` value): data-driven, not
per key.
- Single registry of base magnitudes, `value_registry.unit_characteristics(producer, u_dim)`:
  `Pmax`/`PmaxInjection`/`PmaxConsumption`/`Qmax`/`Qmin`/`Snom`/`Udim`/`Unom=1.0`/`line_XPu`
  (powers in s_nref pu, voltage in Unom pu); plus, in the unit's Snom pu and only when known, `Xeff`
  (the PCS's own `Xeff`, handed by `ModelSetup._fixed_x_eff` to `complete_unit_characteristics`,
  else `[GFM Parameters]` of the producer) and `Xgrid` (the `1/SCR` of the OC or its line's
  reactance). Adding a base = adding a registry entry.
- `resolve_value_definition(defn, chars, sign, origin)` evaluates `[±mult*]Name` |
  `[±mult*](Name+Name)` | numeric; `origin=(section, key)` makes a rejected definition name its
  config file and line (`config.describe_option`).
- Every non-GFM value read pulls from that registry: `_get_pdr` + `_complete_loads` (`model_setup.py`; loads resolve
  voltage against a kV variant, then ÷u_nom), the `Zcc` voltage (`_zcc_voltage`, `[GridCode]
  zcc_voltage`, set by a DTR revision), `ProducerCurves.get_unit_characteristics`/`obtain_value`
  (`curves.py`; backs `setpoint_step_value`, the `{{step_event_*}}` TSO placeholders), the report
  `reference_step_size` scaling (`figure.py`; `report.py` overrides `Unom`→kV). `obtain_value`
  resolves only definitions referencing a magnitude (a `*`, or a possibly signed registry name);
  anything else is a Dynawo parameter value passed verbatim.
- A definition rejected during a simulation → `Invalid test` (`obtain_simulated_curve` turns only
  `SimulationOutcomeError`, the bisection outcomes of `model/parameters.py`, into a failed
  `SimulationResult`; the rest reaches `Benchmark.validate`). `reference_step_size` is read by the
  report alone: a rejected one leaves its test's figures at the default time range
  (`figure._graph_scale`). An aborted PCS returns no results; `report._get_reports` leaves its pages
  out of the PDF.
- Out of scope: GFM (own parsing of `mult*(Xeff+Xgrid)`, `extract_defined_value` for p0/q0) and
  `line_XPu` (DTR reactance-table base `a`/`b`). `line_XFaultPu` resolves against the registry plus
  `XFaultPu`, the DTR reactance of the impedant three-phase fault
  (`generator_variables.calculate_fault_xpu`, at the test's Pmax); without it the
  `Fault_4Lines_InfBus` fault is bolted.

**Storage of types C and D (I16.2)**
- Revision `20260723` splits the storage Fiche I16: I16.1 for type B (base fiche + its delta, in
  Zone 3 alone) and I16.2 for types C and D, a version `Type<categories>.ini` in the delta dir of
  each PCS (`revisions/20260723/PCS/model/BESS/PCS_RTE-I16z{1,3}/TypeCD.ini`, templates in the
  mirrored `reports/`); the base revision has none, I18 not existing.
- `Pcs` picks the version by installation category (`ModelProducer.get_installation_category`:
  `get_generator_category` on the Zone 3 INI whatever zone runs, or, in a performance
  verification, on the INI of each producer's name; `pcs_layers.version_for_category`);
  `load_pcs_config` reads it into the delta layer after the delta, which it patches key by key.
- A version may withdraw a fiche: the revision asks I5 of storage of type B alone (#743), so the
  `TypeCD.ini` of the BESS performance `PCS_RTE-I5` lists its benchmarks as `none`, and
  `Pcs.why_no_test` logs the reason.
- `model/pcs_layers.py` finds a PCS's layers (`Pcs` prepares them with it) and lists the tests a PCS
  runs for a category without preparing it (`tests_it_runs`, restoring the layers loaded before):
  the `CurvesFiles.ini` generated for empty reference curves asks for those, I16.2 for a type C/D
  storage.
- Zone 1 of TypeCD: the setpoint steps on SCR 2 and the I18 tests under their scenario names
  (`S_VolAngStep*`, `S_VolAmpStep*`, `S_SCRup1/down1`, `S_Rocof*`, `S_Fault4-6`), shared settings in
  the `I18*` aliases of the delta's `config_aliases.ini`. It compares the I16.1 curves of #340 (P, Q
  at the controlled node; Ip, Iq at Node2, #813), drawn on its shared page with the `commonz1.tex`
  macros.
- Events: the default `TableInfiniteBus.txt` of `GridVWDisturbance_1Line_InfBusFromTab`
  (`TableFile`: `grid_phase_jump`, `grid_voltage_step`, `grid_frequency0`/`grid_rocof` on the bus
  `OmegaRefPu`, which the `InfiniteBus` Omega model hands the units, after a pre-event ramp to the
  initial frequency); `SCRStepUp/Down_2Lines_InfBus`: a parallel line sized by `switched_SCR`
  (`ModelSetup._get_switched_line`) that a `BooleanTable` (`TableSwitchedLine.txt`) holds open until
  it closes (`line_SwitchOffSignal20 = true`, skipped by `get_line_values`) or an event opens.
- An OC naming its `optional_operating_point` (every I18 test but OC2/OC3) runs only when its PCS's
  `run_<point>` key is true, shipped empty so that setting it is no norm option
  (`Benchmark.__is_run`).
- Criterion 5 tracks the OC's `tracked_magnitude` (`ModelValidator.__tracked_magnitude`,
  `compared_curves.setpoint_label` taking a label) when its event steps no setpoint; tracking errors
  and step-response indicators are relative to the step of the reference response
  (`ModelValidator.__response_step`, `common.get_response_step`: its change, or the peak of a
  transient the OC marks `transient_response`, whose overshoot `get_overshoot` takes towards it).
- Every TypeCD Zone 1 page is the shared `report.I16z1.TypeCD.Test.tex`, which prints the test
  conditions from its description (`report/tables/conditions.py`).
- Supported Dynawo GFM converters (`GridFormingConverterDroopControl`, `GridFormingEpri`, family
  `GFM` in `Storage.ini`) state in the dictionary flags no parameter holds (`ConverterLVControl =
  false`, `SetpointsBehindTransformer = true` for the droop one; `translator.get_stated_flag`): a
  stepped setpoint starts from the value behind its transformer (`GenParams.reference_impedance`,
  `ModelSetup._reference_operating_point`), the node it controls (`GenParams.controls_internal_node2`,
  read by `ModelProducer.controls_internal_node2`). `ConverterLVControl` alone tells the topology
  checks whether an external transformer is expected.
- Droop: the transformer is inside, so Node2 and controlled-node curves are read at the filter
  capacitor: powers in the unit base (`PowersInUnitBase = true`, read by `_unit_power_base`, so
  `_rebase` goes to SNom in one step), voltage on the converter d/q axes (`VoltageNode2Re/Im`, a
  complex pair like any other, modulus = that of Node2).
- EPRI: no `NetworkFrequencyReference`, so `omega_file` leaves it unconnected; for such a unit
  `TableFile` turns the infinite bus `TableUPhase` with the frequency of `TableOmegaRefPu` (the
  I16.2 RoCoF), and Omega-model events (Zone 3 frequency ramp, islanding) do not reach it.
- I18 OC active power is in pu of Pn, the maximum active power of Zone 1 (`Pmax`).
- Examples `BESS/GridFormingDroop`, `BESS/GridFormingEpri`: type C, a Dynawo GFM converter in Zone 1
  and a 40 MW WECC plant at 225 kV in Zone 3, as neither GFM model rides through every Zone 3 test
  (droop loses synchronism in the dips). `BESS/WECC` (15 MW) is type B.

**Voltage setpoint steps of Zone 1** are tracked at the node the unit controls, the curve their
figure draws the setpoint over: InternalNode2 voltage for a unit controlling it
(`compared_curves.tracked_on`, from `ModelValidator`), InternalNode1 otherwise, in I16.1 and I16.2;
errors stay relative to the setpoint step.

**Declared tests (F16)**
- DTR Fiche F16 fixes no test and applies to Zone 3 only: `PCS_RTE-F16z3` ships an empty
  `[PCS-Benchmarks]` and, beside it, the declaration template `F16Description.ini`, which
  `core/initialization.py` copies under that name into the user's templates
  (`_copy_pcs_to_declare`, never over an existing copy). A PCS declaring no benchmark is skipped by
  `_validate_pcs`.
- The producer declares the recorded tests in `<ReferenceCurves>/F16Description.ini`, which `Pcs`
  takes as the user PCS description of the PCS its `[PCS-Benchmarks]` names
  (`pcs_layers.description_declaring`, instead of the configuration dir's), so `cfg.py` keeps six
  layers.
- Every declared test is rendered with the shared `report.F16z3.DeclaredTest.tex`: `_pcs_replace`
  writes one `report.<pcs>.<bm>.<oc>.tex` per OC and hands the template its maps without the `PCS…`
  suffix (`rm`, `thm`, `tem`…) plus `benchmark`/`operatingcondition`.
- F16 error thresholds = the `thr_FT_reftrack_*` family of `[GridCode]`: a PCS names its family with
  `setpoint_tracking_thresholds = FT` in its section; `get_setpoint_tracking_threshold_values` reads
  `thr_<family>_reftrack_*`, the I16 table when none is named. The curves' `is_field_measurements`
  flag plays no part: I16 keeps one table whatever the reference.
- Every declared OC runs, recorded or not; one without its record ends as missing its reference
  curves.
- The Zone 1 model is what zone-1 PCS validate: `ValidationParameters` tells `ModelProducer` whether
  it is required (`_requires_zone1`: any run not limited by `-p` to one zone-3 PCS), and
  `check_validation_model` / `check_validation_curves` demand `Zone1/` only then, so a producer in
  FON delivers `Zone3/` alone for F16.
- A declaration may be of any Zone 3 kind of test; a dip or swell needs the voltage table the
  simulation copies from the shipped PCS dir (`curves_factory.py`), so `PCS_RTE-F16z3` ships the
  `GridVoltageDip/` and `GridVoltageSwell/` tables of I16z3, and those two benchmarks keep their
  names.

## Numerical layer (mutated many times, persisted to disk)

- **Retry** (`runtime/retry_strategy.py`): `run()` walks the remedies of `_remedies()` —
  `_reduce_min_step` → `_increase_accuracy` → `_add_parameters_small_networks` → `_flip_solver`
  (SIM↔IDA) —, each applying its change **and returning what it changed**, which the retry warning
  quotes with the attempt number and why the previous attempt failed.
  - Stops at once on an error in the model inputs, which no remedy settles (`rejects_inputs`: raised
    by the Dynawo layers that read, compile and parameterise the PAR and DYD; a parameter missing
    from a PAR, a variable missing from a model, a file missing from disk).
    `SimulateOutcome.rejected_inputs` carries it to the bolted and HiZ searches, which stop there and
    leave the failure to the test's own simulation.
  - Persists via `replace_placeholders.modify_par_file` / `add_parameters` (`solvers.par`) and
    `modify_jobs_file` (`TSOModel.jobs`).
  - `SolverParams` (`runtime/run_types.py`) is **the** solver state, not a copy: `__reset_solver`
    builds it per OC and `__execute_simulation` hands that object to `run()`, so `get_solver()`
    reports what the retries left. Its `added_parameters` = what `_add_parameters_small_networks`
    wrote into the set of the solver in use, cleared on a flip (the job then reads the other set).
- **Bisection** (`orchestrator/bisection.py`): `find_hiz_fault`, `find_bolted_fault`, `find_cct`.
  - Per-iteration isolated working dir (`_isolated_copy`): a subdirectory of the OC working dir
    cloned without its curves, like the CCT's (`manage_files.clone_as_subdirectory`), never the
    system temp dir. Mutates fault R/X/duration in `TSOModel.par` (`replace_placeholders.fault_par_file`
    / `fault_time`). CCT reads `curves/curves.csv` directly.
  - A HiZ or bolted step is the `simulate_fn` `DynawoCurves` hands them,
    `__simulate_fault_search_step`: in its copy it switches the JOBS to `[Dynawo]
    fault_search_solver_lib` (SIM), stops `fault_search_time_after_clearing` after the fault ends
    (after it starts, if permanent), then runs the retry strategy as any simulation. A step that
    solver cannot simulate is simulated again on the test's `solver_lib`, with a retry strategy of
    its own; those retries run without the switch of solver that ends the usual ones, which the
    repeat on `solver_lib` makes needless. Only the copy's JOBS changes, so the test's own
    simulation runs full length; `reset_solver_fn` puts back the configured solver parameters after
    each step.
  - HiZ: once a step gave a dip, a failing step moves neither bound (it says nothing of the dip); the
    next is tried beside it, alternating sides (`_hiz_step`); five failures in a row end the search.
    A search ending without its dip on SIM runs again on `solver_lib` (`DynawoCurves.__find_hiz_fault`):
    SIM may give a model's dip in jumps the target falls between, as WECC4B's permanent fault does.
  - `parameter_checks.check_fault_search` rejects both keys at start-up, as `check_solver` does
    `solver_lib`.
  - Bolted: bisection for a "sufficient" fault impedance X — converging, with the residual PDR
    voltage under an SNom-interpolated threshold (`bolted_fault_*` keys). Starts at
    `bolted_fault_min_impedance` (one simulation in the common case) and raises X only when the
    simulation fails to converge.

`replace_placeholders.*` (XML/placeholder writers): `src/dycov/files/replace_placeholders.py`.

## Curve post-processing (`runtime/_curves.py`)

`create_curves(variable_translations, input_file, generators, s_nom, s_nref)`: reads the
`;`-separated `curves.csv` (`time` first col), applies sign conventions, joins tool curves
`<name>Re`/`<name>Im` into the complex `<name>` (`_join_complex_parts`, whatever Dynawo variables
feed them) + unit scaling.
- Frequencies stay in pu of `f_nom`, the unit producer curves arrive in and the checks (`freq_1`,
  the I16 ramp) are written in; only figures declared `in_hz` (`fig_W`, `fig_WRef`) draw Hz.
- Network frequency = `NetworkFrequencyPu` on both sides: `create_curves` and `ImportedCurves` copy
  the first `*_NetworkFrequencyPu` under that name unless already there
  (`naming.get_network_frequency_curve`); `fig_WRef` reads that name only.
- Core PCC signals: the `Measurements` pseudo-model columns (`Measurements_BUS_*`).
- Dynawo silently drops a request for a variable its model lacks, so `report_unserved_requests`
  warns for every `.crv` request absent from `curves.csv`, naming the tool curves it feeds.

## Working directory layout

Inputs sit **flat** in the working dir (base-case + producer files copied in). Dynawo writes results
under the subdir `<outputs directory>` of `TSOModel.jobs` names (`outputs`), resolved by
`find_output_dir` (`files/simulation_files.py`).

```
working_oc_dir/          TSOModel.{jobs,par,dyd,crv}, solvers.par, Producer.*, Omega.*, CurvesFiles.ini
working_oc_dir/outputs/  logs/ (dynawo.log)  curves/ (curves.csv)  timeLine/  compilation/  finalState/
```

`simulation_inputs.ini` (`files/simulation_files.SIMULATION_INPUTS_FILE`), written next to each
test's curves after it runs by `DynawoCurves.__record_simulation_inputs`:
- `[Simulation]`: event, initial operating point, the solver the run ended with;
- `[Conditions]`: what `ModelSetup.conditions_ran_with` resolved — operating point at the bus and its
  nominal voltage `u_nom` in kV (the report gives every voltage in kV besides pu), `SCR` or `Zcc` as
  `_get_line` took them, the setpoint step at the bus, the HiZ target dip or the grid frequency
  step, `TableFile.grid_events`, the `u_*` stages of a dip or swell table, and the line,
  switched-line and fault impedances in the TSO PAR once the fault search wrote it
  (`simulation_files.grid_impedances`). Keys = the PCS options defining the values, where one does.
  A test whose fault search ends in error records none.
- `Benchmark` puts the same dict in the results as `ran_with`, printed on every test page next to
  its solver (`report/tables/ran_with.py`) and on the shared I16.2 page as a value column of its
  definitions (`conditions.py`).
- The anonymizer reads the event from lines naming `sim_t_event_start`/`fault_duration` and
  `connect_event_to`, so `[Conditions]` leaves those out; `[Simulation]` holds the last as
  `event_connected_to`.
  `dycov anonymize` rebuilds from it the `[Curves-Metadata]` of the dictionaries it generates
  (`curves/anonymizer/sources.py`, which also accepts the `dycov.log` of older results); without it
  every generated curve set declares its event at t = 0.

The Results tree (`-o`: `<Results>/…/Producer/<PCS>/<benchmark>/<oc>/`) **is** the working dir:
`validation.py` moves it there whole at the end, nothing selected or copied. It is created next to
the `-o` (`Parameters`: `<temporal_path>_<user>_*` in its parent, the current dir without one), so
the move is a rename within one filesystem. Besides the inputs it holds the post-processed
`curves_calculated.csv`, `curves_reference.csv`, `results.json`, and at its root the run's
`dycov_run.log`. Between a test's validation and its report, the curves the report draws (filtered,
not those CSVs) wait in its `curves_set_aside.pkl` (`manage_files.set_curves_aside`, called by
`Benchmark.validate`, which also has the curves manager let go of its last test), so a PCS keeps no
test's curves in memory; the report takes each back as it draws it (`take_curves_back`), and
`_validate_pcs` discards the rest (`discard_curves_set_aside`) before the tree moves to the `-o`.

`--curves-only` (`validate`, `performance`; `Parameters.is_curves_only`) stops each test once
`has_required_curves` wrote its curves: `Benchmark` gives it the simulation outcome
(`Compliance.Simulated` or a failure) without the checks, and `Validation` logs the summary
(`report.log_summary`) without figures or PDF. Same tree minus `results.json` and the report, all
the anonymizer needs; the curve regeneration of the examples runs this way.

Output naming (`curves/naming.py`): internals use `BusPDR_BUS_*` everywhere, but Zone 1 outputs
(saved CSVs, report/figure labels) rename the bus `InternalNode1`, PDR being reserved for the real
connection point (#275); the importer accepts both in Zone 1 reference-curve dictionaries. Unit
curves are named after the DTR nodes (`*_GEN_VoltageNode2`, `*_GEN_ActiveCurrentNode2`,
`*_GEN_ActivePowerControlledNode`…); `naming.from_legacy_name` lets the importer read their former
names (`InjTerminal`, `ControlledPu`) in any zone.

## Grid Forming (`gfm/`)

`dycov generate_gfm_envelopes` is analytical, no Dynawo: `GFMGeneration` (`generator.py`) runs
`Pcs.generate` → `Benchmark.generate` → `OperatingCondition.generate` → `GridForming.generate`
(`gfm.py`), whose calculator (`calculators/`, named by the benchmark `calculator` key) returns the
`P`/`Ip`/`Iq` envelopes (RoCoF bounds `P` unless the PCS names `envelope_magnitude`, as I18 does).
- The producer INI's `generator_type` (`gfm/producer.py`, which reads exactly the INI it is given)
  picks the PCS tree. `gfm/BESS`: the DTR Fiche I18 as one Zone 1 PCS, `PCS_RTE-I18z1`, added by
  revision `20260723` and so described in its delta alone
  (`templates/revisions/20260723/PCS/gfm/BESS`). Its scenarios inherit the settings of their test
  from the `*Test` aliases of `config_aliases.ini`, the active power of its OCs and its
  `Pmax/PminMOISTunnel` fractions of Pn (`0.95*Pnom`); the PCS fixes `Xeff` 0.27 and `H` 5 whatever the producer
  declares; the `PlantOC1/4/5/6/7` aliases name their `optional_operating_point`, run only on
  `run_OC<n>`, as in I16.2. `gfm/PPM`: the four PCS agreed before the fiche. Generator and
  validation list the PCS of the shipped tree, the delta and the user's dir.
- A declared `Imax` bounds every envelope (`gfm.py`).
- `GFMParameters` holds the run (`Parameters` of the CLI, or `ValidationParameters`), using its
  working and output dirs. Powers come from `[GFM Parameters]` (the PGU) over `[DEFAULT]`, in pu of
  its `Pnom`, the rated active power the fiche takes as base (`get_nominal_active_power`; a former
  `Snom` is read as `Pnom` until the next release, warned by `check_producer_values` before the PCS
  are shared out among processes, which copy what was reported).
- Envelopes that cannot be obtained (missing `Pnom`, D or H) → `Compliance.InvalidTest`; a
  generation obtaining none exits with an error.
- Every OC with envelopes writes `results.json`, describing them (magnitude, EMT, event duration,
  figure parameters), which `outputs.read_envelopes` reads back with the CSV.
- `gfm/report.py` writes a page per test (`templates/reports/gfm/report.GFMTest.tex`) and a section
  per PCS (`templates/reports/gfm/<tech>/<PCS>`, `prepare_pcs_report`); `create_pdf` compiles the
  envelope PDF on the main `report.tex` (`gridforming` drops the Dynawo header and the step-response
  appendix). `report.compile_pdf` runs pdflatex three times for both reports: with a page per test
  the contents span several pages, and only a third pass numbers them right.

**I18 in the performance**
- `Validation` (`validate/validation.py`) adds the `gfm/BESS` PCS to those of `performance/BESS` for
  a storage given its curves (`_GRID_FORMING_UNITS`, `__checks_grid_forming_curves`: a run on a model
  leaves them out, DyCoV does not simulate them) of type C or D (`__takes_grid_forming_tests`,
  `get_generator_category` on `[DEFAULT]`). Each producer gets its own `GFMParameters`: its INI
  (`ModelProducer.get_producer_ini`, describing the PGU: `[GFM Parameters]` with an optional `emt`,
  Pmin from `p_max_consumption`), its curves, the `-g` envelopes (`<dir>/<producer>/` or `<dir>`).
- `_validate_pcs` sends a GFM PCS to `_check_grid_forming_pcs`, which generates instead of
  simulating, turns each `GFMTestReport` into a `Summary` and writes the tests' section with
  `show_report()`, with the criteria the user altered (`[GFM]` is a norm section, which
  `altered_criteria(grid_forming=True)` names for these tests alone).
- `GridForming._obtain_envelopes` checks the unit's values (`check_producer_values`, also run once by
  `generate_gfm_envelopes`) before each test: a value no envelope can use → `InvalidTest`. No
  envelopes nor `[GFM Parameters]` → `Compliance.WithoutEnvelopes`; curves missing U, Ip or Iq, or
  ending before the envelope without the unit settled (inside the final band over the last `[GFM]
  steady_state_duration` after the event: `_settled`) → `WithoutProducerCurves`.
- `verification/curves_compliance.py` reads the curves through `CurvesImporter` (Zone 1 naming) and
  checks them unfiltered, the fiche setting no filter (which one is pending RTE): the envelope over
  the time both cover, and the Ip and Iq damping with `sigpro/matrix_pencil.py` (the fiche's Matrix
  Pencil method) on the curve sampled every 5 ms, from 5 ms after the event to the end of the
  envelope or the curve.
- Unlike RTE's implementation, which fits six poles whatever the curve holds, the pencil parameter is
  a third of the samples and only the poles of the modes present are kept: those of the largest
  singular values down to the last one above `damping_rank_tolerance` of the largest that is
  `damping_rank_gap` times the next, and past it while the next drop is steeper, not to split the
  pair of an oscillation shorter than a period (`_order`); noise, rounding and the kink of a current
  limit give none. `_oscillates_in` drops the modes whose window holds less than half their period,
  and those below `damping_min_amplitude`; `results.json` adds the verdict.
- `report.create_pdf` inputs `commonz1`/`commonz3` only when copied, which a performance
  verification does not.

## Logging (`logging/`)

`dycov_logging` is one process-wide `DycovLogger`.
- `init_handlers` (from `core/initialization.py`) keeps its arguments, so a pool worker that did not
  inherit the handlers rebuilds them through `worker_initializer` (the case from Python 3.14,
  `forkserver` being the default start method on Linux). Such a worker rereads the configuration files, so the same
  initializer restores what the run set up in memory (`config.run_layers()`: default and user layers
  with `--user-config` and run-time `set_value` applied, and the revision delta).
- Handlers: the console; the shared, rotating `~/.config/dycov/log/dycov.log`, accumulating every run
  of the user; the execution log `dycov_run.log`, added by `add_run_handler` once the working dir
  exists, closed by `close_run_handler` right before that dir moves to the `-o`. It is a plain
  `FileHandler` on purpose: several processes append to it, and a rotation they could interleave
  would corrupt it.
- `worker_initializer` also traps the end signals in the worker, which a forked one would otherwise
  answer with the main process's shutdown: `_end_worker` stops the Dynawo and LaTeX processes the
  worker launched, then unwinds it while in its pool's task loop, or exits it at once once out of it
  (where an exception would reach the exit handlers it runs). A signal arriving as the worker starts
  to wait (for a task, or the queue lock) leaves that wait blocked and the handler pending, so a
  thread woken by `signal.set_wakeup_fd` delivers it again until the handler runs.
- Every record names its test — `set_test_context(pcs, benchmark, oc, producer)`
  (`logging/test_context.py`, thread-local) and the prefixing `_ContextAdapter` — only while it runs:
  `Benchmark.validate` clears it as each test ends, `Pcs.validate` once its tests are over, aborted
  or not, so the report, the next PCS and the summary log without one. `warn_once(logger, message)`
  reports once something that holds for the whole test, however often its check runs, forgetting it
  when the context changes.
- `Benchmark.validate` opens each OC with `Start (n/N)` and closes it with `Done in Xs ->
  <compliance>`; in between, the simulation the curves come from logs `Dynawo ran in Xs` (Dynawo's
  own time), and every retry attempt, bisection runs included, logs its time at DEBUG.

## Shell completion (CLI)

`cli/cli_parsers.py` is the single source: `shtab.add_argument_to()` adds `--print-completion
<shell>`, and every path argument declares `completion=shtab.FILE|DIRECTORY` through
`_add_argument`, so new commands and options need no completion code.
`installers/install_bash_completion.sh` generates the bash script into
`<venv>/share/bash-completion/completions/dycov` and sources it from the venv's `activate`; called by
`build_and_install.sh` and `installers/linux_install.sh`. The distribution image generates it in its
`Dockerfile` and loads it from `/etc/profile.d/dycov.sh`.
