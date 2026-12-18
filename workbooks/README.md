# Workbooks

The blank workbooks an installation is described in, one per standard the tool models:

- `Producer_IEC.xlsx` — IEC 61400-27-1 models
- `Producer_WECC.xlsx` — WECC models

Copy the one that matches your model, fill it in, and hand it to the tool, which reads
every input from it:

```console
dycov excel2inputs Producer_IEC.xlsx
dycov validate --excel Producer_IEC.xlsx
dycov performance --excel Producer_IEC.xlsx
```

The `format_version` cell of the `Infos générales ->` sheet names the DyCoV release that
changed the template last, so a release that leaves it alone keeps the number. DyCoV reads a
workbook of another version, of none, or of a standard it does not know with a warning: copy
its data into the template of the release.

A boolean parameter takes `True` or `False` from the list of its cell. The tool also reads
`vrai`/`faux`, `oui`/`non` and `1`/`0`, and stops at any other value, naming the sheet and the
parameter, because Dynawo would read it as false. `RefFlag`, in the `REPC` sheet of the WECC
template, is an integer instead: `0` for reactive power control and `1` for voltage control,
from the list of its cell.

The row labels of the `Signaux zone 1` and `Signaux zone 3` sheets are what the tool matches
to know which curve each row describes: a label it does not recognise is dropped, and the
curve it names is then missing from the reference dictionary. The names it accepts are
listed in `excel_names.ini`, next to your configuration file.
