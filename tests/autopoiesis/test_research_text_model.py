"""The signal learned from the words of filings. All filings and returns here are SYNTHETIC."""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

pytest.importorskip("numpy")
from test_research_alpha_loop import _panel

from autopoiesis.research import breadth, filings, text_model


def _told(n=1200, words=30, seed=0):
    rng = np.random.default_rng(seed)
    days = sorted(date(2017, 1, 1) + timedelta(days=int(d)) for d in rng.integers(0, 1000, n))
    return text_model.Filings([f"T{i % 60}" for i in range(n)], days, rng.normal(size=(n, words)).astype(np.float32))


def _outcomes(told, weight, noise=1.0, wait=30, seed=1):
    y = told.x @ weight + noise * np.random.default_rng(seed).normal(size=len(told.filed))
    return text_model.Outcomes(np.arange(len(y)), y, [d + timedelta(days=wait) for d in told.filed])


def test_words_that_came_before_good_returns_are_found():
    told, weight = _told(), np.zeros(30)
    weight[3], weight[7] = 0.3, -0.3
    score, models = text_model.walk(told, [_outcomes(told, weight)])
    beta = models[-1][2]
    assert beta.argmax() == 3 and beta.argmin() == 7
    late = np.array([d >= date(2019, 1, 1) for d in told.filed])
    assert np.corrcoef(score[late], (told.x @ weight)[late])[0, 1] > 0.8


def test_a_score_does_not_change_when_later_outcomes_do():
    told, weight = _told(), np.zeros(30)
    a = _outcomes(told, weight)
    b = text_model.Outcomes(a.row, a.y.copy(), a.known)
    cut = date(2018, 7, 1)
    b.y[[i for i, d in enumerate(a.known) if d >= cut]] *= -4
    first, second = text_model.walk(told, [a])[0], text_model.walk(told, [b])[0]
    before = np.array([d < date(2018, 10, 1) for d in told.filed])
    assert np.array_equal(first[before], second[before], equal_nan=True) and not np.array_equal(first[~before], second[~before], equal_nan=True)


def test_nothing_is_scored_without_enough_outcomes(monkeypatch):
    told = _told(300)
    score, models = text_model.walk(told, [_outcomes(told, np.zeros(30))])
    assert not models and np.isnan(score).all()


def test_an_outcome_starts_after_the_filing_can_be_used():
    panel = _panel()
    symbol = panel.symbols[0]
    t = 270
    day = panel.calendar[t - breadth.DELAY - 1]  # the last bar the reset at `t` reads
    told = text_model.Filings([symbol], [day], np.zeros((1, 1), np.float32))
    bases: dict = {}
    panel.returns[t - 1:] = 0.0
    base = text_model.outcomes(panel, told, 260, 330, bases)
    assert base.known == [panel.calendar[t + text_model.WEEKS * breadth.EVERY - 1]] and base.y[0] == 0
    panel.returns[t - 1, 0] = 0.5  # the day before the first position is nobody's return
    assert text_model.outcomes(panel, told, 260, 330, bases).y[0] == 0
    panel.returns[t, 0] = 0.5
    assert text_model.outcomes(panel, told, 260, 330, bases).y[0] > 0


def test_a_change_counts_both_ways_and_ignores_unknown_words():
    column = {"growth": 0, "loss": 1}
    got = text_model.change({"growth": 9, "other": 7}, {"loss": 4, "other": 12}, column)
    assert got == pytest.approx([0.75, -0.5])


def test_scores_join_the_measures_a_filing_has():
    panel = _panel()
    symbol, day = panel.symbols[0], panel.calendar[300]
    breadth.attach_filings(panel, {symbol: [(day.isoformat(), {"cash_profit": 0.1})]})
    before = panel.filings
    text_model.attach(panel, text_model.Filings([symbol, symbol], [day, day], np.zeros((2, 1))), np.array([0.7, np.nan]))
    assert panel.filings[symbol] == [(300, {"cash_profit": 0.1, "text_learned": 0.7})]
    assert before[symbol] == [(300, {"cash_profit": 0.1})]  # the table it was given is left alone


def test_the_form_a_year_before_is_paired():
    row = lambda adsh, month, filed: {"cik": 1, "form": "10-Q", "month": month, "adsh": adsh, "ticker": "AA", "filed": filed}  # noqa: E731
    got = list(filings.with_year_before([row("b", "201703", "2017-05-01"), row("a", "201603", "2016-05-01"), row("c", "201706", "2017-08-01")]))
    assert [(f["adsh"], before) for f, before in got] == [("b", "a")]


def test_releases_are_counted_and_paired_with_the_year_before(monkeypatch, tmp_path):
    import gzip
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    import text_model as tool

    (tmp_path / "sec-releases").mkdir()
    (tmp_path / "sec-financial-statements").mkdir()
    (tmp_path / "sec-financial-statements" / "2017q1.zip").touch()
    rows = [[7, f"r{y}", f"{y}-02-0{y % 10}", "t"] for y in (2016, 2017, 2018)]
    (tmp_path / "sec-releases" / "index.json").write_text(json.dumps(rows))
    for n, (_, adsh, _, _) in enumerate(rows):
        text = "<p>" + "growth in every market of ours " * (100 + n) + "</p>"
        (tmp_path / "sec-releases" / f"{adsh}.html.gz").write_bytes(gzip.compress(text.encode()))
    named = [{"cik": 7, "ticker": "OLD", "filed": "2016-03-01"}, {"cik": 7, "ticker": "NEW", "filed": "2017-03-01"}]
    monkeypatch.setattr(tool.filings, "read_index", lambda path: named)
    monkeypatch.setattr(text_model, "FIRST_FIT", date(2018, 1, 1))
    tool.prepare(tmp_path, "releases", 1)
    with np.load(tmp_path / "release-changes.npz") as f:
        assert f["tickers"].tolist() == ["NEW", "NEW"] and f["filed"].tolist() == ["2017-02-07", "2018-02-08"]
        assert "growth" in f["words"].tolist() and np.abs(f["x"]).max() < 1e-6  # the same mix of words
