# DyCoV tutorials — Reading guide

This directory contains the user‑facing tutorials for DyCoV.

These tutorials explain how to use DyCoV once it is installed and are
intended to be read in the following order.

---

## Prerequisites

Before following the tutorials in this directory, make sure that DyCoV is
installed using one of the supported installation methods:

- Using the prebuilt distribution image (recommended)
- Native Linux installation (advanced users only)

Detailed instructions are in the *Installation* chapter of the user manual.
If you are browsing the source repository, the same content is available in
[`../installation/`](../installation/).

---

## 1. First steps

This tutorial explains
- what DyCoV does,
- the available workflows,
- the meaning of Zone 1 and Zone 3 validations.

See: [First steps](first_steps.md)

---

## 2. Preparing inputs

This tutorial explains
- how to organize input directories,
- supported curve formats (COMTRADE, EUROSTAG, CSV),
- required metadata and DICT files.

See: [Preparing inputs](preparing_inputs.md)

---

## 3. RMS model validation

This tutorial explains:
- RMS validation according to PCS‑I16,
- differences between PPM and BESS,
- Zone 1 / Zone 3 validation logic,
- interpretation of results.

See: [RMS model validation](rms_model_validation.md)

### Declaring the on-site tests of PCS F16

This tutorial explains, step by step:
- how to write the `F16Description.ini` delivered with the commissioning records,
- how to declare the recorded tests at the active power levels the fiche fixes,
- how to activate and configure each compliance test of DyCoV for them.

See: [Declaring the on-site tests of PCS F16](f16_declaring_recorded_tests.md)

---

## 4. Electrical performance verification

This tutorial explains:
- grid‑code performance validation,
- PCS execution without reference curves,
- simulation‑based and curve‑based workflows.

See: [Electrical performance verification](electrical_performance_verification.md)

---

## 5. Grid‑Forming (GFM) analysis

This tutorial explains:
- Grid‑Forming envelope calculation from the parameters of the unit,
- supported disturbance scenarios,
- interpretation of admissible envelopes,
- a single damping, or a highest and a lowest one whose envelopes are merged.

See: [Grid‑Forming (GFM) analysis](grid_forming_analysis.md)

---

## 6. Supporting documentation

The following document provides additional guidance applicable to multiple workflows.

### Understanding reports

This document explains:
- the structure of DyCoV reports,
- the organization by PCS,
- how to interpret plots, KPIs and compliance checks.

It applies to both RMS model validation and electrical performance verification.

See: [Understanding DyCoV reports](understanding_reports.md)

---

## 7. Advanced topics

The following tutorials cover advanced usage scenarios and are intended for experienced users.

### Advanced PCS customization

Learn how to:
- customize existing PCS behavior,
- override operating conditions,
- add new operating conditions,
- adapt report templates,

**without modifying DyCoV source code**.

See: [Advanced PCS customization](advanced_pcs_customization.md)

### Advanced configuration

Learn how to:
- select which PCS, benchmarks and operating conditions are executed,
- adjust compliance thresholds used in model validation,
- control logging verbosity for diagnostics and debugging,

**without modifying DyCoV source code**.

See: [Advanced configuration](advanced_configuration.md)
