# `tools/scripts` — shell tooling for **dycov**

| Script | What it does |
| --- | --- |
| `test_tool.sh` | Runs the bundled examples: model validation, performance verification and envelope generation. Documented below. |
| `regenerate_curves.sh` | Regenerates every curve directory of the examples, the last step before a release. It is the launcher of the four stages below. See the final section. |
| `regenerate_f16.sh` | Stage 1: declares the tests of the DTR Fiche F16 in every Model example and announces the delivery of their records. |
| `regenerate_producer_inis.sh` | Stage 2: writes the producer each curve directory declares. |
| `regenerate_reference_curves.sh` | Stage 3: runs every Model example and writes its reference curves. |
| `regenerate_one_example.sh` | The whole cycle of one Model example: run, check, anonymize, write. Stage 3 is this, once per example. |
| `regenerate_producer_curves.sh` | Stage 4: writes the curves a producer delivers instead of a model, Model and Performance. |
| `curves_common.sh` | What the four stages share: the anonymizer's settings, and how a curve directory is written. Sourced, not run. |
| `example_inputs.py` | Writes the inputs of a curve directory — the producer declaration and the F16 one — from `example_inputs.ini`. |
| `declared_tests.py` | Checks that a run covered every test the PCS and the examples declare. |
| `overall_results.py` | Counts the overall result of every test in a log of `test_tool.sh`, for its summary. |
| `fetch_example_curves.sh` | Puts the curves of the examples in a clone, from the asset of a release. The quick alternative to regenerating them. |
| `models.sh` | The catalogue of Model examples, sourced by both of the above. Adding an example is one edit here. |
| `extract_curves.sh` | Pulls the curves of a results tree into a flat directory. |
| `run_complexity_analysis.sh` | Runs the complexity analysis of `tools/analysis`. |

***

# `test_tool.sh` — Integration Runner for **dycov**

This script orchestrates automated runs of **dycov** to **validate models**, **verify performance**, and **generate envelopes** across the project’s examples. It supports filtering by **IEC**, **WECC** and **Grid Forming** families, controls input/output locations, and runs tasks **in parallel** to speed up execution. At the end of the run, it also **summarizes Overall Result counts** and produces CSV and optional charts.

> **Path:** `tools/scripts/test_tool.sh`  
> **Phases:**
>
> *   **Validation** — `dycov validate` for Wind / Photovoltaics / BESS
> *   **Performance** — `dycov performance` for selected topologies and models
> *   **Envelope Generation** — `dycov generate_gfm_envelopes` for GFM (Overdamped / Underdamped / Fusion)

***

## 1) Prerequisites

*   **Dynawo** installed and accessible; pass the launcher with `-l` (default: `dynawo.sh`).
*   Examples tree (default: `./examples`).
*   Write permissions on the results directory (default: `../Results`).
*   A revision of the DTR, which has no default: `[DTR] current` in your `config.ini`, or pass
    `--user-config tools/scripts/release.ini`, which names the revision the example curves follow.

> **Tip:**
>
> ```bash
> export DYNAWOPATH=/opt/dynawo/bin
> tools/scripts/test_tool.sh --launcher "$DYNAWOPATH/dynawo.sh"
> ```

***

## 2) Quick Start

```bash
tools/scripts/test_tool.sh
```

Running with **no options** will:

*   Include the **IEC**, **WECC** and **Grid Forming** models (defaults).
*   Run **Validation + Performance + Envelope Generation** (all enabled by default).
*   Use `./examples` as input and `../Results` as output.
*   Write the run log to `../Results/test_tool.log`.
*   Execute each validation in **parallel** with up to **4 processes**.
*   Produce an **Overall Result summary** (CSV + optional PNG + HTML) at the end.

***

## 3) Command-Line Options

```text
-l, --launcher <path>   Dynawo launcher script (default: dynawo.sh)
-e, --examples <path>   Examples root path (default: ./examples)
-o, --output <path>     Output/results path (default: ../Results)
-r, --remove            Remove the output path if it exists (clean run)

--iec                   Include only IEC families (disables WECC and GFM)
--wecc                  Include only WECC families (disables IEC and GFM)
--gfm                   Include only Grid Forming families (disables IEC and WECC)

-v, --validate          Run only the Model Validation
-p, --performance       Run only the Electrical Performance Verification
-g, --generate          Run only the Envelope Generation (GFM)

-h, --help              Show help
```

### Defaults & interactions

*   Defaults: `iec_models=true`, `wecc_models=true`, `gfm_models=true`, `validate=true`, `performance=true`, `generate=true`.
*   `--iec`, `--wecc` and `--gfm` each keep only their own family.
*   Phase selectors are **exclusive**: choosing one sets the other two to `false`.
*   `--remove` cleans the output dir before the run.

***

## 4) What runs in each validation

### A) Validation — `dycov validate`

*   **IEC Wind**: `IECA2015`, `IECA2020`, `IECA2020WithProtections`, `IECB2015`, `IECB2020`, `IECB2020WithProtections`
*   **WECC Wind**: `WECC31`, `WECC32`, `WECC4A`, `WECC4B` (`WECC4`, the multi-generator example, is not usable yet and is left out)
*   **WECC PV**: `WECCCurrentSource`, `WECCVoltageSource1`, `WECCVoltageSource2`, `WECCVoltageSource3`, `WECCVoltageSource4`
*   **WECC BESS**: `WECC`
*   **Grid Forming BESS**: `GridFormingDroop` and `GridFormingEpri`, installations of type C validated against the Fiche I16.2: their Zone 1 unit is the droop and the EPRI Grid Forming converter of Dynawo, and their Zone 3 a WECC storage plant of 40 MW at 225 kV, the size that makes them type C
*   Paths per model:
    *   Input: `${examples_path}/Model/<Family>/<Model>/Dynawo`
    *   References: `${examples_path}/Model/<Family>/<Model>/ReferenceCurves`
    *   Output: `${results_path}/Model/<Family>/<Model>`
*   Runs up to **4 validations in parallel**.

### B) Performance — `dycov performance`

*   **Topologies**: `Single`, `SingleAux`, `SingleAuxI`, `SingleI`
*   **Models**: `GeneratorSynchronousFourWindingsTGov1SexsPss2a`, `IECB2015`, `IECB2020`, `WECC4B`
*   Paths per (topology, model):
    *   Input: `${examples_path}/Performance/<Topology>/<Model>/Dynawo`
    *   Output: `${results_path}/Performance/<Topology>/<Model>`
*   Runs up to **4 jobs in parallel**.

### C) Envelope Generation — `dycov generate_gfm_envelopes`

*   **GFM_Options**: `Overdamped`, `Underdamped`, `Fusion`
*   Paths per model:
    *   Input: `${examples_path}/GFM/<GFM_Options>/Producer.ini`
    *   Output: `${results_path}/Envelopes/<Model>`
*   Runs up to **4 generators in parallel**.

***

## 5) Logging & Overall Result summary

*   Log file: `../Results/test_tool.log`
*   The script redirects stdout/stderr to the log but prints green INFO lines to the console.
*   **Overall Result summary**:
    *   Parses the log to count labels:  
        `Compliant`, `Non-compliant`, `Invalid test`, `Failed simulation`,  
        `Undefined validations`, `Test without curves`,  
        `Test without reference curves`, `Test without producer curves`,  
        `Fault simulation fails`, `Fault dip unachievable`, `Simulation time out`
    *   Outputs:
        *   **CSV**: `../Results/test_tool.log.overall_result_counts.csv`
        *   **PNG**: `../Results/overall_result_counts.png` (if Matplotlib available)
        *   **HTML**: `../Results/overall_result_counts.html` (if Plotly available)
    *   Prints totals and percentages to the log and announces file paths on the console.
*   **Exit status**: a dycov run that fails is logged as `ERROR: exit code <n>: <command>`, and
    the script exits with 1 once every phase and the summary have run, naming the phases that
    failed. A verdict is not a failure: a non-compliant test still ends its run with 0.

***

## 6) Examples

```bash
# Full run (IEC + WECC + Grid Forming; all validations; default paths)
tools/scripts/test_tool.sh

# Clean run (remove previous results, then run everything)
tools/scripts/test_tool.sh --remove

# Only Validation on IEC, custom launcher & output
tools/scripts/test_tool.sh --iec --validate \
  --launcher /opt/dynawo/bin/dynawo.sh \
  --output ./Results_Validate_IEC

# Performance only on WECC
tools/scripts/test_tool.sh --wecc --performance --output ./Results_Perf_WECC

# Envelope generation only (GFM)
tools/scripts/test_tool.sh --generate

# Custom examples path
tools/scripts/test_tool.sh --examples /home/marcos/project/examples
```

***

## 7) Troubleshooting & best practices

*   A failed run does not stop the others: the script exits with 1 at the end, as section 5 describes. Check `../Results/test_tool.log`.
*   Provide a full path to `dynawo.sh` via `--launcher` if not on PATH.
*   Keep Validation and Performance runs separate for clean logs; use `--remove` for reproducibility and version outputs via `--output`.

***

## 8) Maintainers’ notes

*   Parallelism: commands are dispatched via `xargs -P 4 -I { } bash -c "{ }"`. Adjust `-P` for concurrency.
*   Function exports: `run_dycov_validate`, `run_dycov_performance`, `run_dycov_generate` are `export -f` so `xargs` can invoke them in subshells.
*   Timing: each sub-command prints elapsed seconds; the total time is reported at the end.

***

# `regenerate_curves.sh` — the curves the examples ship

`examples/**/ReferenceCurves` and `examples/**/ProducerCurves` are **not versioned**: nothing in
them is — not the curves, not their dictionaries, not the declarations beside them. They are
written whole, once per release, by this command, and what it writes is what
`installers/prepare_release.sh` packs as the `dycov_examples.zip` asset of the release, which is
how the installer and the image get them, and how `fetch_example_curves.sh` brings them back into
a clone.

```bash
tools/scripts/regenerate_curves.sh --launcher "$DYNAWOPATH/dynawo.sh"
```

It launches four stages, each a script of its own that can be run alone. The order is not a
matter of taste:

1.  **`regenerate_f16.sh`** — writes the F16 declaration of every Model example, and the index of
    its reference curves when it has none, which the tool writes from the model and without which
    the run does not start. It has to be first: a test of Fiche F16 is run because the
    declaration names it, so the declaration goes in before the run, and the run is then what
    produces the curves the record is made of.
2.  **`regenerate_producer_inis.sh`** — writes the producer each curve directory declares, from
    the model whose curves it ships.
3.  **`regenerate_reference_curves.sh`** — the reference curves of every Model example. Each
    one is a cycle of its own (`regenerate_one_example.sh`): it is run, checked against the
    tests it declares, anonymized and written before the next is started, so its curves are
    usable while the rest are still running, one that fails costs only itself, and redoing one
    is a single command.
4.  **`regenerate_producer_curves.sh`** — writes the curves a producer delivers instead of a
    model: the Model ones from the run of stage 3, the Performance ones from a run of their own,
    in performance mode.

Run `--help` on any of them for what it does. Six things are worth knowing before using it:

*   **One regeneration writes the set of one revision of the DTR.** It follows the revision
    `release.ini` names, the newest the release implements, unless `--dtr <YYYYMMDD>` asks for
    another one the tool implements. Every run of every stage reads `release.ini`, or, for another
    revision, a copy of it written in the working path, so asking for one changes nothing in the
    repository; the F16 declaration of stage 1 takes the power levels, the checks and the figures
    of the template of the declaration as that revision writes it. Stage 4 reads the run of
    stage 3, so it follows the revision of that run, and stops when asked for another one; so
    does `--reuse`, which anonymizes the runs as the revision they followed, and stops when they
    followed several, or another than the one asked for. A test the revision does not run leaves
    no curve, and `examples/.curves-release` records the revision with the commit.
*   **The run stops at the curves.** The anonymizer reads only the curves of each test and
    the record of what its simulation ran with, so the runs of stages 3 and 4 pass
    `--curves-only`: no check, no figure, no report. The summary of each run still lists
    every test, with the outcome of its simulation, and that is what the coverage check
    reads.
*   **The simulation stays.** A reference curve is the simulation that produced it, reduced to
    the samples that carry its shape and given the noise of a measurement, with nothing filtered
    out. On the examples the de-ripple of the anonymizer only ever caught the response of a
    model — the three steps in which an IEC turbine answers a fault, the current a storage unit
    swings at the bottom of a dip — never an oscillation of the solver, so the script turns it
    off and says so in its own `--help`.
*   **Nothing is deduced.** The producer of a curve directory is the producer of the example its
    curves come from, named in `models.sh`; what no model states — the apparent power, the steps
    of the F16 tests — is in `example_inputs.ini`. Both are data, not logic.
*   **Each directory is written whole.** The curves, their dictionaries and the index of both
    come from the anonymized run, so a test that is no longer run leaves nothing behind, and the
    dictionaries carry the event of the run that produced them rather than a stale one.
*   **The run needs no console.** Everything it reports goes to the log as well, so it can be
    launched from a pipeline, and `-y` answers the only question it would otherwise ask.

Review the result before trusting it: a regeneration that moves a verdict is telling you something
about the examples, not only about the curves. Nothing it writes appears in `git status`: the curve
directories are ignored whole.
