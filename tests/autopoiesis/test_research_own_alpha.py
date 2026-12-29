"""The portfolio that finds its own signals. All returns here are SYNTHETIC."""
from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("numpy")
from test_research_alpha_loop import _panel

from autopoiesis.research import alpha_loop, breadth, own_alpha

HOW = alpha_loop.Learner()
PUBLISHED = [{"terms": [{"field": "volatility", "window": 63, "sign": -1}]}, {"terms": [{"field": "cash_profit", "window": 63, "sign": 1}]}]


def _past(means, days=1000, risk=3.0, seed=0):
    x = np.random.default_rng(seed).normal(size=(days, len(means)))
    x = (x - x.mean(axis=0)) / x.std(axis=0)
    return x * risk / 100 / 252 ** 0.5 + np.array(means) / 25200


def test_every_basic_signal_is_there_once():
    signals, signs = own_alpha.every_signal(PUBLISHED)
    keys = [(s["terms"][0]["field"], s["terms"][0]["window"]) for s in signals]
    assert len(set(keys)) == len(keys) and sum(k[0] == "cash_profit" for k in keys) == 1
    assert not {k[0] for k in keys} & set(own_alpha.LEFT_OUT)
    assert signs[keys.index(("volatility", 63))] == -1 and signs[keys.index(("cash_profit", 63))] == 1 and np.abs(signs).sum() == 2


def test_a_signal_comes_in_the_right_way_round_and_the_rest_stay_small():
    got = own_alpha.believer(np.zeros(20))(_past([8.0, -8.0] + [0.0] * 18), np.zeros(20), HOW)
    assert got[0] > 0 > got[1] and np.abs(got[2:]).max() < 0.1 * got[0]


def test_a_signal_that_does_not_pay_for_its_trading_is_not_held():
    # 3% a year before cost; 20 cents traded a day on each dollar costs 5% a year
    past = _past([3.0, 3.0])
    got = own_alpha.believer(np.zeros(2))(past, np.array([0.0, 0.2]), HOW)
    assert got[0] > 0 and got[1] == 0


def test_a_published_sign_is_a_head_start_that_the_record_overrules():
    believe = own_alpha.believer(np.array([1.0, 0.0]))
    assert believe(_past([0.0, 0.0], 100), np.zeros(2), HOW)[0] > 0
    assert believe(_past([-6.0, 0.0], 2000), np.zeros(2), HOW)[0] < 0


def test_nothing_is_held_before_there_is_a_record():
    assert not own_alpha.believer(np.ones(3))(_past([9.0] * 3, own_alpha.ENOUGH - 1), np.zeros(3), HOW).any()


def test_the_mix_is_the_best_one():
    rng = np.random.default_rng(2)
    a = rng.normal(size=(6, 6))
    cov, mean, cost = a @ a.T + np.eye(6), rng.normal(size=6), np.full(6, 0.3)
    value = lambda w: mean @ w - cost @ np.abs(w) - w @ cov @ w / 2  # noqa: E731
    best = own_alpha.signed_mix(mean, cov, cost)
    assert all(value(best) >= value(best + rng.normal(scale=0.01, size=6)) for _ in range(500))


def test_what_comes_later_does_not_change_what_was_held():
    def run(panel):
        signals, signs = own_alpha.every_signal(PUBLISHED[:1])
        steps = alpha_loop.positions(panel, alpha_loop.signal_scores(signals), 260, 420, pace=own_alpha.PACE)
        return alpha_loop.combine(steps, len(panel.symbols), 330, believe=own_alpha.believer(signs))
    a, b = _panel(), _panel()
    b.returns[400:] *= -3
    first, second = run(a), run(b)
    early = [i for i, (t, _) in enumerate(first["weights"]) if t <= 400]
    assert early and all(np.array_equal(first["weights"][i][1], second["weights"][i][1]) for i in early)


def test_a_slower_pace_trades_less():
    panel, signals = _panel(), alpha_loop.signal_scores([breadth.parse_signal({"terms": [{"field": "return", "window": 21, "sign": 1}]})])
    whole, slow = (alpha_loop.positions(panel, signals, 260, 360, pace=p) for p in (1.0, 0.15))
    assert sum(s.traded[0] for s in slow[1:]) < 0.4 * sum(s.traded[0] for s in whole[1:])
    assert all(abs(np.abs(s.weights).sum() - 1) < 1e-9 for s in slow)
