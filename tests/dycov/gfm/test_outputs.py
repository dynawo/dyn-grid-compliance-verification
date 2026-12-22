#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
# marinjl@aia.es
# omsg@aia.es
# demiguelm@aia.es
#

import numpy as np
import pytest

from dycov.configuration.cfg import config
from dycov.gfm import outputs
from dycov.gfm.outputs import find_end_trim_index, find_start_trim_index, plot_results


@pytest.mark.parametrize("find_index", [find_start_trim_index, find_end_trim_index])
@pytest.mark.parametrize(
    "signals",
    [
        (np.array([0.0, 1, 2, 3]), np.zeros(3), np.zeros(4)),
        (np.array([0.0, 0, 0, 3]), np.zeros(3), np.zeros(4)),
        (np.zeros(4), np.zeros(4), np.zeros(5)),
    ],
)
def test_trim_indices_reject_signals_of_different_lengths(find_index, signals):
    with pytest.raises(ValueError, match="same length"):
        find_index(*signals)


def _plot(path, **options):
    time = np.linspace(0.0, 1.0, 50)
    signal = np.where(time < 0.5, 0.0, 1.0)
    arguments = dict(
        path=path / "figure",
        title="Figure",
        magnitude="P",
        time_array=time,
        event_time=0.5,
        shift_time=0.0,
        pcc_signal=signal,
        lower_envelope=signal - 0.1,
        upper_envelope=signal + 0.1,
        output_format="png&html",
    )
    arguments.update(options)
    plot_results(**arguments)


@pytest.mark.parametrize("output_format", ["", "pdf", "svg&jpg"])
def test_plot_rejects_a_format_that_names_no_output(tmp_path, output_format):
    with pytest.raises(ValueError, match="png, html or both"):
        _plot(tmp_path, output_format=output_format)
    assert not list(tmp_path.iterdir())


def test_plot_rejects_a_format_that_is_not_text(tmp_path):
    with pytest.raises(TypeError, match="output format must be text"):
        _plot(tmp_path, output_format=None)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "lengths",
    [
        dict(time_array=np.linspace(0.0, 1.0, 40)),
        dict(lower_envelope=np.zeros(40)),
        dict(extra_envelopes={"envelope_overdamped": np.zeros(40)}),
    ],
)
def test_plot_rejects_a_time_or_envelope_of_another_length(tmp_path, lengths):
    with pytest.raises(ValueError, match="same length"):
        _plot(tmp_path, **lengths)
    assert not list(tmp_path.iterdir())


def test_plot_names_the_response_of_every_set(tmp_path):
    time = np.linspace(0.0, 1.0, 50)
    other_response = np.where(time < 0.5, 0.0, 0.8)
    _plot(
        tmp_path,
        response_name="Dmax",
        extra_envelopes={"response_Dmin": other_response, "upper_Dmin": other_response + 0.1},
    )

    html = (tmp_path / "figure.html").read_text()
    assert '"name":"Ideal response, Dmax"' in html
    assert '"name":"Ideal response, Dmin"' in html
    assert '"name":"Upper Dmin"' in html
    assert (tmp_path / "figure.png").is_file()


_SIMULATED = 0.3


@pytest.fixture
def figures(monkeypatch):
    """What the PNG and the HTML figures draw: the time range of the PNG and, by label, the time
    and the values of each curve of either figure."""
    drawn = {}

    def save_png(*args, **kwargs):
        axes = outputs.plt.gca()
        drawn["png_xlim"] = axes.get_xlim()
        drawn["png_legend"] = [text.get_text() for text in axes.get_legend().get_texts()]
        drawn["png"] = {
            line.get_label(): (np.asarray(line.get_xdata()), np.asarray(line.get_ydata()))
            for line in axes.get_lines()
        }

    def save_html(figure, *args, **kwargs):
        drawn["html_legend"] = [
            trace.name for trace in figure.data if trace.name and trace.showlegend is not False
        ]
        drawn["html_annotations"] = [annotation.text for annotation in figure.layout.annotations]
        drawn["html_lines"] = [shape.x0 for shape in figure.layout.shapes if shape.type == "line"]
        drawn["html"] = {
            trace.name: (np.asarray(trace.x), np.asarray(trace.y))
            for trace in figure.data
            if trace.name
        }

    monkeypatch.setattr(outputs.plt, "savefig", save_png)
    monkeypatch.setattr(outputs.go.Figure, "write_html", save_html)
    return drawn


@pytest.fixture
def preevent_share():
    """Sets the share of the time after the event the figures show before it, and puts back the
    one the configuration had."""
    kept = config.get_value("Figures", "graph_preevent_trange_pct", "15")
    yield lambda pct: config.set_value("Figures", "graph_preevent_trange_pct", str(pct))
    config.set_value("Figures", "graph_preevent_trange_pct", kept)


def _plot_simulated(path, **options):
    """A figure of the response to an event at 0, whose envelopes start at the event, with the
    producer curve on their time and, simulated, from before the event."""
    time = np.linspace(0.0, 5.0, 501)
    signal = 1.0 - np.exp(-time)
    arguments = dict(
        time_array=time,
        event_time=0.0,
        pcc_signal=signal,
        lower_envelope=signal - 0.1,
        upper_envelope=signal + 0.1,
        producer_signal=signal,
        simulated_curve=lambda times: np.where(times < 0, _SIMULATED, np.nan),
    )
    arguments.update(options)
    _plot(path, **arguments)


@pytest.mark.parametrize("figure", ["png", "html"])
def test_a_simulated_curve_is_drawn_from_before_the_event(tmp_path, figures, figure):
    _plot_simulated(tmp_path)

    time, values = figures[figure]["Simulated"]
    assert time[0] == pytest.approx(-0.75)
    assert np.all(np.diff(time) > 0)
    assert values[time < 0] == pytest.approx(np.full(np.sum(time < 0), _SIMULATED))
    assert np.sum(time < 0) == 75
    assert values[time >= 0] == pytest.approx(1.0 - np.exp(-time[time >= 0]))


def test_the_png_figure_starts_where_the_simulated_curve_does(tmp_path, figures):
    _plot_simulated(tmp_path)

    assert figures["png_xlim"] == pytest.approx((-0.75, 5.0))


@pytest.mark.parametrize("figure", ["png", "html"])
def test_the_envelopes_keep_their_time_before_a_simulated_curve(tmp_path, figures, figure):
    _plot_simulated(tmp_path)

    for name in ("Envelopes", "Ideal response"):
        time, _ = figures[figure][name]
        assert time[0] == pytest.approx(0.0)


def test_the_time_before_the_event_is_the_share_the_figures_are_given(
    tmp_path, figures, preevent_share
):
    preevent_share(50)

    _plot_simulated(tmp_path)

    time, _ = figures["png"]["Simulated"]
    assert time[0] == pytest.approx(-2.5)


def test_the_time_before_the_event_is_that_of_a_second_after_it_at_the_least(tmp_path, figures):
    time = np.linspace(0.0, 0.5, 51)
    signal = 1.0 - np.exp(-10 * time)

    _plot_simulated(
        tmp_path,
        time_array=time,
        pcc_signal=signal,
        lower_envelope=signal - 0.1,
        upper_envelope=signal + 0.1,
        producer_signal=signal,
    )

    time, _ = figures["png"]["Simulated"]
    assert time[0] == pytest.approx(-0.15)


def test_the_time_before_the_event_is_a_share_of_the_time_drawn_after_it(tmp_path, figures):
    time = np.linspace(0.0, 5.0, 501)
    # Settled at 2 s, so the figure ends 10 steps later, at 2.09 s, before its envelopes do
    signal = np.minimum(time, 2.0)

    _plot_simulated(
        tmp_path,
        pcc_signal=signal,
        lower_envelope=signal - 0.1,
        upper_envelope=signal + 0.1,
        producer_signal=signal,
    )

    time, _ = figures["png"]["Simulated"]
    assert figures["png_xlim"] == pytest.approx((-0.15 * 2.09, 2.09))
    assert time[0] == pytest.approx(-0.15 * 2.09)


def test_a_figure_that_starts_before_that_time_draws_the_curve_on_the_time_of_the_envelopes(
    tmp_path, figures
):
    time = np.linspace(-1.0, 5.0, 601)
    signal = np.sin(time)

    _plot_simulated(
        tmp_path,
        time_array=time,
        pcc_signal=signal,
        lower_envelope=signal - 0.1,
        upper_envelope=signal + 0.1,
        producer_signal=signal,
    )

    producer_time, values = figures["png"]["Simulated"]
    assert producer_time == pytest.approx(time)
    assert values == pytest.approx(signal)


@pytest.mark.parametrize("figure", ["png", "html"])
def test_a_producer_curve_that_is_not_simulated_is_drawn_from_the_event(tmp_path, figures, figure):
    _plot_simulated(tmp_path, simulated_curve=None)

    time, _ = figures[figure]["Provided curve"]
    assert time[0] == pytest.approx(0.0)
    assert figures["png_xlim"] == pytest.approx((0.0, 5.0))


def test_without_a_producer_signal_the_simulated_curve_is_not_drawn(tmp_path, figures):
    _plot_simulated(tmp_path, producer_signal=None)

    for figure in ("png", "html"):
        assert not {"Simulated", "Provided curve"} & set(figures[figure])
    assert figures["png_xlim"] == pytest.approx((0.0, 5.0))


@pytest.mark.parametrize(
    "simulated_curve, curve",
    [(None, "Provided curve"), (lambda times: np.full_like(times, _SIMULATED), "Simulated")],
)
def test_the_legend_says_what_each_curve_is(tmp_path, figures, simulated_curve, curve):
    _plot_simulated(tmp_path, simulated_curve=simulated_curve)

    assert figures["png_legend"] == ["Ideal response", "Envelopes", curve]
    assert figures["html_legend"] == ["Envelopes", "Ideal response", curve]


def test_the_event_line_is_drawn_without_a_label(tmp_path, figures):
    _plot_simulated(tmp_path, params_list=["P0 = 0.500 pu"])

    lines = [label for label in figures["png"] if label.startswith("_")]
    assert len(lines) == 2
    assert figures["html_lines"] == [0.0]
    assert all("Event" not in text for text in figures["html_annotations"])


def test_the_legend_names_the_set_of_each_response_and_of_its_envelopes(tmp_path, figures):
    time = np.linspace(0.0, 5.0, 501)
    other_response = 1.0 - np.exp(-2 * time)

    _plot_simulated(
        tmp_path,
        response_name="Dmax",
        extra_envelopes={
            "response_Dmin": other_response,
            "upper_Dmin": other_response + 0.1,
            "lower_Dmin": other_response - 0.1,
        },
    )

    assert figures["png_legend"] == [
        "Upper Dmin",
        "Lower Dmin",
        "Ideal response, Dmax",
        "Ideal response, Dmin",
        "Envelopes",
        "Simulated",
    ]
