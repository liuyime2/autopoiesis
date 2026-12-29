"""The learning portfolio: it uses only the past, pays its costs, and drops what does not pay.

All prices and effects are synthetic. Usage: pytest tests/autopoiesis/test_research_alpha_loop.py -q
"""
from __future__ import annotations

import pytest

np = pytest.importorskip("numpy")

from test_research_breadth import _panel

from autopoiesis.research import alpha_loop as al
from autopoiesis.research import breadth

START, JUDGED = 253, 400


def _steps(panel, count=4, seed=3, end=620):
    return al.positions(panel, al.random_scores(np.random.default_rng(seed), len(panel.symbols), count), START, end)


def test_later_returns_cannot_change_earlier_weights():
    panel = _panel()
    names = len(panel.symbols)
    whole = al.combine(_steps(panel), names, JUDGED)["weights"]
    other = _panel()
    other.returns[500:] = -3 * other.returns[500:]
    changed = al.combine(_steps(other), names, JUDGED)["weights"]
    for (t, a), (u, b) in zip(whole, changed, strict=True):
        assert t == u
        if t - breadth.DELAY <= 500:
            assert np.array_equal(a, b)
    assert any(not np.array_equal(a, b) for (t, a), (_, b) in zip(whole, changed, strict=True) if t > 520)


def test_weights_move_to_the_signal_that_pays_and_leave_the_one_that_loses():
    panel = _panel()
    planted = np.array([0.4, -0.4, 0.0, 0.0])
    mix = al.combine(_steps(panel), len(panel.symbols), JUDGED, planted=planted)["weights"][-1][1]
    assert mix[0] == mix.max() and mix[1] == 0 and mix.min() >= 0 and mix.sum() == pytest.approx(1)


def test_without_learning_the_past_changes_nothing_but_risk():
    past = np.random.default_rng(0).normal(0, 0.01, (300, 2))
    how = al.Learner(learn=False, cost=0.0)
    assert np.allclose(al.beliefs(past, np.zeros(2), how), al.beliefs(past + [0.01, -0.01], np.zeros(2), how))


def test_nothing_is_held_when_every_signal_costs_more_than_it_is_thought_to_earn():
    panel = _panel()
    out = al.combine(_steps(panel), len(panel.symbols), JUDGED, al.Learner(learn=False, cost=0.05))
    assert not out["net"].any() and all(not m.any() for _, m in out["weights"])


def test_cost_is_charged_on_what_the_whole_portfolio_trades():
    panel = _panel()
    out = al.combine(_steps(panel, count=1), len(panel.symbols), JUDGED, al.Learner(learn=False, prior_pct=50.0))
    paid = out["gross"] - out["net"]
    assert paid[0] == pytest.approx(breadth.COST)  # the first dollar is bought whole
    assert (paid >= 0).all() and np.count_nonzero(paid) == len(range(out["start"], 620, breadth.EVERY))


def test_a_copy_of_a_signal_does_not_get_a_second_share():
    x = np.random.default_rng(1).normal(0, 0.01, (600, 2))
    three = np.column_stack([x[:, 0], x[:, 0], x[:, 1]])
    how = al.Learner(learn=False, cost=0.0, shrink=0.02)
    mix = al.beliefs(three, np.zeros(3), how)
    assert mix[0] + mix[1] == pytest.approx(mix[2], rel=0.15)


def test_the_return_is_that_of_the_positions():
    panel = _panel()
    steps = _steps(panel, count=1)
    out = al.combine(steps, len(panel.symbols), JUDGED, al.Learner(learn=False, prior_pct=50.0))
    s = next(s for s in steps if s.t >= JUDGED)
    assert np.allclose(out["gross"][:5], panel.returns[s.t:s.stop][:, s.cols] @ s.weights[:, 0])


def test_a_signal_without_data_takes_no_weight():
    past = np.random.default_rng(2).normal(0.001, 0.01, (300, 2))
    past[:, 1] = 0.0
    assert al.beliefs(past, np.zeros(2), al.Learner())[1] == 0


def test_the_window_opens_once_and_only_with_enough_history(tmp_path, monkeypatch):
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    import alpha_loop as tool

    panel = _panel()
    spec = {"family": "f", "signals": json.dumps([{"terms": [{"field": "volatility", "window": 63, "sign": -1}]}])}
    monkeypatch.setattr(tool.prereg, "load_verified_spec", lambda *a: (spec, "sha", {}))
    monkeypatch.setattr(tool, "JUDGED_FROM", panel.calendar[300])
    ledger = tmp_path / "ledger.jsonl"

    def loaded(start):
        return lambda *a: (panel, start, 620, [breadth.parse_signal(s) for s in json.loads(spec["signals"])])

    monkeypatch.setattr(tool, "load", loaded(252))
    with pytest.raises(SystemExit, match="too little history"):
        tool.history(tmp_path / "x.spec", None, tmp_path, ledger, draws=1)
    assert not ledger.exists() or not ledger.read_text().strip()
    monkeypatch.setattr(tool, "load", loaded(253))
    tool.history(tmp_path / "x.spec", None, tmp_path, ledger, draws=1)
    assert json.loads(ledger.read_text().splitlines()[0])["verdict"] == "OPENED"
    with pytest.raises(SystemExit, match="already opened"):
        tool.history(tmp_path / "x.spec", None, tmp_path, ledger, draws=1)


def test_figures_and_text_of_one_filing_become_one_row():
    import alpha_loop as tool

    rows = {"A": [("2018-02-01", {"cash_profit": 0.1}), ("2018-05-01", {"cash_profit": 0.2}), ("2018-02-01", {"text_same": 0.9})]}
    assert tool.together(rows)["A"] == [("2018-02-01", {"cash_profit": 0.1, "text_same": 0.9}), ("2018-05-01", {"cash_profit": 0.2})]


def test_the_confirmation_years_start_where_the_history_is_long_enough():
    """The bars begin on 2016-01-04, so 2017-01-03 has 252 sessions before it and the test needs 253."""
    from datetime import date

    import signal_breadth

    assert signal_breadth.PHASES["confirm"][3] == date(2017, 1, 4)
