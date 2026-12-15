# reports

Contains the LaTex report files of the PCS. It is made up of these directories:
* **model/PPM**: DyCoV Model Validation tests (Power Parks)
* **performance/PPM**: Electric Performance tests (Power Parks)
* **performance/SM**: Electric Performance tests (Synchronous Machines)
* **gfm/BESS** and **gfm/PPM**: Grid Forming tests, one section by PCS; every test is rendered
  with the shared page `gfm/report.GFMTest.tex`

# Resources of every report

The logo `TSO_logo.pdf`, the placeholder `fig_placeholder.pdf` drawn for a missing figure and the
illustration of the appendix `step_response_characteristics.png` placed in this directory replace
the packaged ones in every report.

# Modify an existing PCS

1. Create the PCS directory, if it does not exist, of the desired verification mode.
2. Enter to the PCS directory of the desired verification mode.
3. Create the LaTex report file for new Operating Conditions.
   
# Add a new PCS

1. Create the PCS directory of the desired verification mode.
2. Enter to the PCS directory of the desired verification mode.
3. Create the LaTex report file for new PCS.

Note: It is recommended to split the LaTex report as follows:
* the main report with:
  * title.
  * table if contents.
  * a block to include the Operating Condition reports.
  * bibliography.
* a report by Operating Condition with:
  * Simulation description.
  * Simulation results.
  * Analysis of results.
  * Compliance checks.