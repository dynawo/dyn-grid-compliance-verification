#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""The images the report draws of its own, compiled with the lookup of its figures, which takes
the placeholder of a missing figure for one it does not find: the illustration of the appendix
took it in every report (#891)."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from dycov.files import manage_files

pytestmark = pytest.mark.skipif(shutil.which("pdflatex") is None, reason="needs pdflatex")

REPORT = (
    Path(__file__).resolve().parents[4] / "src" / "dycov" / "templates" / "reports" / "report.tex"
)


def test_the_report_finds_every_image_of_its_own(tmp_path):
    template = REPORT.read_text()
    lookup = template[template.index("\\let\\dycovgraphics") : template.index("\\begin{document}")]
    images = re.findall(r"\\includegraphics\[[^]]*\]\{[^}]*\}", template)
    templates = tmp_path / "templates"
    templates.mkdir()
    manage_files.copy_latex_files([templates], tmp_path, "Producer")
    (tmp_path / "images.tex").write_text(
        "\\documentclass{article}\n\\usepackage{graphicx}\n"
        + lookup
        + "\\begin{document}\n"
        + "\n\n".join(images)
        + "\n\\end{document}\n"
    )

    run = subprocess.run(
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "images.tex"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )

    assert run.returncode == 0, run.stdout[-2000:]
    assert images
    log = (tmp_path / "images.log").read_text(errors="replace")
    assert "step_response_characteristics.png" in log
    assert "fig_placeholder.pdf" not in log
