# Grid‑Forming (GFM) analysis with DyCoV

**Scope:** Generation and analysis of Grid‑Forming (GFM) admissible envelopes
from the parameters of the unit, as supported by DyCoV.

---

## 1. Overview

At a high level, this workflow characterizes the dynamic capabilities of a Grid‑Forming unit
from its parameters. Grid‑Forming (GFM) analysis in DyCoV is a **workflow without Dynawo**
used to compute **admissible dynamic envelopes** for Grid‑Forming units.

Unlike other DyCoV workflows:
- no Dynawo simulation is run,
- no reference curves are required,
- no comparison against PCS thresholds is performed.

This workflow produces **envelopes** that characterize
the admissible dynamic response of a Grid‑Forming unit
for specific disturbance families.

The envelope generation is independent from the RMS model validation. The
electrical performance verification of a storage unit, on the other hand,
checks the curves of its Grid Forming tests against these envelopes, the tests
of the DTR Fiche I18 (see [section 11](#11-checking-the-curves-of-a-storage-unit)).

---

## 2. Conceptual objective

GFM analysis aims to determine whether a Grid‑Forming unit can operate
safely and stably under specific dynamic disturbances by computing 
**upper and lower admissible response bounds**.

Typical questions addressed by GFM analysis include:
- *Is the unit robust against a sudden voltage angle step?*
- *What is the admissible active‑power response envelope?*
- *How do inertia and damping parameters constrain the response?*

The result is not a “pass/fail” verdict but a **quantitative envelope**
that may be:
- examined visually,
- compared against external requirements,
- reused in engineering studies.

---

## 3. Supported GFM cases in DyCoV

DyCoV currently supports GFM envelope generation for
**four predefined disturbance families**.

Each case corresponds to a well-defined formulation
and a specific class of grid disturbance:

- **Amplitude Step** — reactive current envelopes in response to a grid
  voltage amplitude step.
- **Phase Jump** — active current response to a sudden change in the grid
  voltage phase angle; in `PCS_RTE-IGFM1`, simulated from the transfer function
  of the converter whatever its damping.
- **RoCoF** (Rate of Change of Frequency) — active power response to a
  frequency ramp, or active current response for the Fiche I18;
  finite-duration events are modeled by superimposing step responses.
- **SCR Jump** — active current response following a sudden change in the
  Short Circuit Ratio (grid impedance), differentiated between overdamped and
  underdamped responses.

The supported cases are implemented directly in DyCoV
and exposed through the GFM workflow.

---

## 4. Inputs required

GFM analysis requires **only the parameters of the unit**.
No network model and no Dynawo simulation is involved.

Inputs describe:
- nominal electrical quantities,
- GFM control parameters,
- disturbance definition.

### 4.1 Input files

GFM inputs are provided through a `Producer.ini` file with two sections:

- `[DEFAULT]` — the general quantities of the installation (nominal voltage
  and operating limits),
- `[GFM Parameters]` — the parameters specific to the GFM envelope
  calculation.

The structure of the inputs is illustrated in the project examples
under `examples/GFM/`.

---

### 4.2 GFM parameters reference

**General quantities and operating limits**, defined in the `[DEFAULT]`
section of `Producer.ini`:

| Parameter | Description |
|-----------|-------------|
| `generator_type` | Kind of unit, `BESS` (the DTR Fiche I18) or `PPM` (the tests agreed before it) |
| `u_nom` | Nominal voltage at the PDR bus (kV). Allowed values: 400, 225, 150, 90, 63 (land) and 132, 66 (offshore) |
| `p_max_injection` | Maximum active power injection (MW) |
| `p_min_injection` | Minimum active power injection (MW, negative for absorption) |
| `p_max_consumption` | Maximum consumption (MW), as the INI file of a performance verification declares it; when present, it gives the minimum active power instead of `p_min_injection` |
| `q_max` | Maximum reactive power (MVar) |
| `q_min` | Minimum reactive power (MVar) |

The remaining parameters are defined inside the `[GFM Parameters]` section,
which may also declare the powers above when the unit under test, the PGU,
differs from the installation `[DEFAULT]` describes (see
[section 11](#11-checking-the-curves-of-a-storage-unit)): its values are used
instead.

**Nominal quantities:**

| Parameter | Description |
|-----------|-------------|
| `Pnom` | Rated active power of the PGU (MW), the Pn of the DTR Fiche I18: the base of every value in pu, of which the operating points are fractions. `Snom`, its former name, is read as `Pnom` until the next release, with a warning |

**Control parameters:**

| Parameter | Description |
|-----------|-------------|
| `Xeff` | Effective reactance (pu). The DTR Fiche I18 fixes 0.27 pu, which its events and envelopes use whatever the unit declares; this value serves the PCS of a power park module |
| `Dmax` | Highest damping coefficient of the unit |
| `Dmin` | Lowest damping coefficient of the unit, equal to `Dmax` for a single one |
| `H` | Inertia constant (s). The Fiche I18 fixes 5 s (TR = 10 s): its envelopes use that value whatever the file says |
| `Imax` | Optional short-duration maximum current (pu of `Pnom`), which the Fiche I18 asks the manufacturer to define; when declared, it bounds every envelope |

The keys of earlier releases, `D` with `H`, or `D_Overdamped`, `H_Overdamped`,
`D_Underdamped` and `H_Underdamped`, are still read for this release, with a
warning, when neither `Dmax` nor `Dmin` is given. Rename them. `Dmax`, `Dmin`
and `H` go together: a file that gives one of them without the others stops
the run.

**Output and timing settings:**

| Parameter | Description |
|-----------|-------------|
| `save_all_envelopes` | If `true` and the unit has two dampings, the CSV output includes the envelopes of each damping in addition to the final merged envelope |
| `emt_delay` | Time shift (s) applied to the envelopes when running in EMT mode (`-e`); defaults to 0.02 when absent |
| `emt` | If `true`, the curves of the unit come from EMT simulations and its envelopes are always generated in EMT mode, by `generate_gfm_envelopes` and by the performance verification alike; defaults to `false` |

> **Note**
> `RatioMin` and `RatioMax` — the bounds applied to parameter variations for
> the sensitivity analysis — are **not** read from `Producer.ini`. They belong
> to the tool's PCS configuration (the settings of each test of
> `PCS_RTE-I18z1`, and most `PCS_RTE-IGFMx` templates, define their own values;
> when a template does not, both bounds default to 1.0) and can be overridden
> through the tool configuration like any other PCS option.
> So do the settings of the converter model behind the phase jumps of
> `PCS_RTE-IGFM1`: `Tpll`, the time constant of its PLL filter (0.01 s);
> `KddSlope` and `KddOffset`, the linear fit of its angle damping on D
> (0.1656 and 2.0022); and `MarginLowDelay`, the delay of its response scaled
> by `MarginLow` (0.01 s). The values in brackets apply when the PCS gives none,
> or a `Tpll` of 0.

---

### 4.3 Two dampings, merged

DyCoV calculates the envelopes of `Dmax` and of `Dmin`, both with `H`, and
merges them: the maximum of the upper limits and the minimum of the lower
limits of both. The merged envelopes cover the response of the unit at either
damping. When `Dmax` equals `Dmin`, the unit has a single damping and the
envelopes are its own.

---

## 5. Examples and directory organization

Every DyCoV installation provides ready‑to‑run GFM examples structured as:

```text
examples/
└── GFM/
    ├── Overdamped/
    │   └── Producer.ini
    ├── Underdamped/
    │   └── Producer.ini
    └── Fusion/
        └── Producer.ini
```

Each subdirectory represents a specific GFM configuration: a single damping
at which the response is overdamped, a single one at which it is
underdamped, and a highest and lowest damping whose envelopes are merged
(`Fusion`).

---

## 6. Generating GFM envelopes

### 6.1 CLI entry point

GFM analysis is executed using the dedicated command:

```bash
dycov generate_gfm_envelopes
```

---

### 6.2 Example execution

From a directory containing a valid GFM input file:

```bash
dycov generate_gfm_envelopes -i Producer.ini
```

DyCoV computes:

*   the admissible upper and lower envelopes,
*   derived quantities required by the selected GFM case.

By default, the results are written to a `Results/` directory created next to
the input file; use `-o` to choose a different location:

```bash
dycov generate_gfm_envelopes -i Producer.ini -o gfm_results
```

### 6.3 EMT mode

By default the envelopes are meant to be compared against RMS simulations.
Pass `-e`/`--emt` to generate envelopes for comparison against EMT
simulations instead:

```bash
dycov generate_gfm_envelopes -i Producer.ini -e
```

In EMT mode, the envelopes and the PCC signal are shifted in time by the
`emt_delay` value (in seconds) defined in `[GFM Parameters]`, to account for
the initial response of an EMT simulation. Without EMT mode, `emt_delay` has
no effect. During the delay of a phase jump of `PCS_RTE-IGFM1`, the envelopes
span from the initial active current to the values they start from once the
delay is over, so they hold both a unit that has not responded yet and one
that already has. A unit may also declare `emt = true` in `[GFM Parameters]`,
which puts every generation of its envelopes in EMT mode.

---

## 7. Results and outputs

GFM analysis results are written to a structured `Results/` directory.

The output hierarchy reflects:
- the GFM PCS family,
- the disturbance scenario,
- the operating condition.

### 7.1 Results directory structure

A typical structure is:

```text
Results/
├── Reports/
│   └── report.pdf
└── <PCS>/
    └── S_<Scenario>/
        └── OC<k>/
            ├── *.csv
            ├── *.png
            ├── *.html
            ├── *_ini_dump*.txt
            └── results.json
```

Where:

- `<PCS>` identifies the GFM PCS: `PCS_RTE-I18z1` for a storage unit,
  `PCS_RTE-IGFM1` to `4` for a power park module.
- `S_<Scenario>` identifies the disturbance scenario
  (e.g. voltage angle step, voltage amplitude step, SCR variation, RoCoF).
- `OC<k>` identifies a specific operating condition for that scenario.

---

### 7.2 Generated artifacts

For each combination of PCS, scenario and operating condition, DyCoV generates:

- **CSV file** containing the numerical time series of the admissible
  envelopes (upper and lower bounds for the relevant signal: $P$, $I_p$ or $I_q$).
  When the unit has two dampings and `save_all_envelopes = true`, the file also
  includes the envelopes of each.
- **PNG figure** providing a static visualization of the envelopes alongside
  the PCC signal; with two dampings, it also draws the response at `Dmin` and,
  with `save_all_envelopes = true`, the envelopes of each damping.
- **HTML file** providing an interactive visualization of the same content.
- **INI dump file (`*_ini_dump*.txt`)** containing the exact set of input
  parameters used for that calculation, including internally derived values
  such as the damping ratio $\varepsilon$, one per damping when there are two.
- **`results.json`** describing the envelopes: the magnitude they bound,
  whether they are for EMT simulations, the duration of the event and the
  parameters of the test. The performance verification reads it back, with
  the CSV file, when it is given the envelopes.

The **PDF report** in `Reports/` gathers every test, with a page per test: its
parameters, its envelope figure and a link to the HTML one.

---

### 7.3 Interpretation

Each envelope represents the **admissible dynamic response bounds**
for a given disturbance and operating condition.

GFM analysis does not provide a pass/fail verdict.
Interpretation of envelopes depends on the applicable
engineering or regulatory framework.

---

## 8. Interpreting results

These envelopes can be used in engineering analyses to:

*   assess control robustness,
*   compare design alternatives,
*   support certification or internal validation processes.

Interpretation of envelopes is the responsibility of the user
and depends on the applicable regulatory or engineering framework.

---

## 9. Common clarifications

*   GFM analysis does **not** execute Dynawo.
*   Reference curves are **not** used.
*   Zone 1 / Zone 3 logic does **not** apply.
*   Results are deterministic: they depend on the parameters alone.
*   Multiple configurations may be evaluated independently.

---

## 10. Next steps

After GFM analysis, you may:

* refine GFM control parameters,
* compare envelopes across scenarios,
* proceed with RMS or performance studies using validated control assumptions,
  such as:
  - [RMS model validation](rms_model_validation.md)
  - [electrical performance verification](electrical_performance_verification.md)


---

## 11. Checking the curves of a storage unit

The performance verification of a storage installation of type C or D given
its curves, `dycov performance -c`, runs the tests of the DTR Fiche I18 along
with those of the other fiches, as `PCS_RTE-I18z1`; the fiche is one the
revision 20260723 of the DTR adds, so a run on an earlier revision leaves it
out. A run on the Dynawo model of the installation (`-m`) simulates them on
the model of the PGU in the `Zone1` subdirectory of the model, laid out as in a
model validation, and leaves them out when there is none. Given its curves, the
curves of each test, among the curves of the producer
(`ProducerCurves/<producer>/PCS_RTE-I18z1.<scenario>.<OC>.csv` and its `.dict`),
are checked against the envelopes of the test and the damping criterion of the
fiche. The `[DEFAULT]` section of the `Producer.ini` describes the
installation, from which its type follows, and the `[GFM Parameters]` section
the single converter the fiche tests, the PGU: its `Pnom` and, when they
differ from those of the installation, its powers. The envelopes come from one
of two places:

* the output of `dycov generate_gfm_envelopes`, given with `-g`, as the fiche
  has RTE send them to the producer. It holds a subdirectory per producer,
  named after it, or a single output that serves every producer:

  ```bash
  dycov generate_gfm_envelopes -i ProducerCurves/Producer.ini -o Envelopes
  dycov performance -c ProducerCurves -g Envelopes
  ```

* or else the `[GFM Parameters]` of the INI file of the producer, which the
  performance verification generates them from. The same INI file serves both
  commands.

A producer that declares no `[GFM Parameters]`, and whose envelopes are not
given, has its tests reported as missing the envelopes; `-p PCS_RTE-I18z1`
limits the run to the Grid Forming tests. The report lists every test in its
summary, and the tests whose curves were judged have a page with the figure of
the envelopes and the curve, and the checks with their verdict. The criteria
are described in the user manual, under *Grid Forming tests in the performance
verification*.

---

## References

*   RTE — Technical Reference Documentation (DTR)
*   Analytical Grid‑Forming control theory
*   Dynawo documentation