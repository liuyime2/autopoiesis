"""Tests for replay-driven RSI discovery (`autopoiesis.research.replay_rsi`).

All series constructed here are SYNTHETIC test fixtures (explicitly labelled) used
to verify zero look-ahead, exposure-matched benchmarking, Holm multiple-testing
control, E1 false-positive control, E2 planted-signal recovery, and Probation-only
spec output. They are not market evidence.
"""

from __future__ import annotations

import math
import random
from datetime import datetime, timedelta, timezone

from autopoiesis.models import RULE_SIGNALS
from autopoiesis.regime import Bar
from autopoiesis.research import trials
from autopoiesis.research.backtest import RuleDecision
from autopoiesis.research.replay_rsi import (
    PASS_REPLAY_RSI,
    bar_returns_from_decisions,
    calibrate_null_and_signal,
    default_rule_grid,
    screen_rule_candidates,
    synthetic_bars,
)

T0 = datetime(2025, 1, 2, tzinfo=timezone.utc)


def _bars(prices: list[float]) -> list[Bar]:
    return [Bar(T0 + timedelta(days=i), p) for i, p in enumerate(prices)]


def _decisions(actions: list[str]) -> list[RuleDecision]:
    return [
        RuleDecision(
            timestamp=T0 + timedelta(days=i),
            action=act,  # type: ignore[arg-type]
            quantity=1,
            price=100.0,
            reason="synthetic",
        )
        for i, act in enumerate(actions)
    ]


def test_bar_returns_no_lookahead_and_exposure_matched_benchmark():
    prices = [100.0, 102.0, 101.0, 105.0, 104.0]
    actions = ["HOLD", "BUY", "HOLD", "SELL", "HOLD"]
    strat, bench = bar_returns_from_decisions(
        _bars(prices),
        _decisions(actions),
        commission_pct=0.1,
        slippage_pct=0.05,
    )
    # Bar 0->1: HOLD -> pos=0 (no trade cost).
    # Bar 1->2: BUY -> pos=1, return = 101/102 - 1 minus cost 0.0015.
    # Bar 2->3: HOLD -> pos=1, return = 105/101 - 1.
    # Bar 3->4: SELL -> pos=0, return = 0 minus exit cost 0.0015.
    assert len(strat) == len(bench) == 4
    assert strat[0] == 0.0
    assert math.isclose(strat[1], (101.0 / 102.0 - 1.0) - 0.0015, rel_tol=1e-9)
    assert math.isclose(strat[2], 105.0 / 101.0 - 1.0, rel_tol=1e-9)
    assert math.isclose(strat[3], -0.0015, rel_tol=1e-9)
    # Active fraction is 2 / 4 = 0.5 -> benchmark earns half of each bar's return.
    assert math.isclose(bench[0], 0.5 * (102.0 / 100.0 - 1.0), rel_tol=1e-9)
    assert math.isclose(bench[2], 0.5 * (105.0 / 101.0 - 1.0), rel_tol=1e-9)


def test_default_rule_grid_covers_all_signals():
    grid = default_rule_grid()
    seen_signals = {row["signal"] for row in grid}
    assert seen_signals == set(RULE_SIGNALS)
    assert len(grid) == len(RULE_SIGNALS) * 3 * 3 * 2


def test_screen_recovers_planted_signal_and_records_trials(tmp_path):
    """SYNTHETIC planted-signal fixture: positive conditional drift after z-score breakout."""
    rng = random.Random(20261127)
    prices = [100.0]
    for _ in range(520):
        r = rng.gauss(0.0, 0.01)
        if len(prices) >= 6:
            window = prices[-6:-1]
            mu = sum(window) / 5.0
            sd = math.sqrt(sum((x - mu) ** 2 for x in window) / 5.0)
            if sd > 0:
                z = (prices[-1] - mu) / sd
                if z > 0.5:
                    r += 0.004
                elif z < -0.5:
                    r -= 0.002
        prices.append(max(1.0, prices[-1] * (1.0 + r)))

    cand = [{
        "signal": "z_score",
        "lookback": 5,
        "threshold_pct": 0.5,
        "when_above": "BUY",
        "when_below": "SELL",
        "quantity": 1,
        "confidence": 0.7,
    }, {
        "signal": "z_score",
        "lookback": 5,
        "threshold_pct": 0.5,
        "when_above": "SELL",
        "when_below": "BUY",
        "quantity": 1,
        "confidence": 0.7,
    }]
    trials_file = tmp_path / "research_trials.jsonl"
    results = screen_rule_candidates(
        {"SYN": _bars(prices)},
        candidates=cand,
        n_folds=6,
        min_oos_trades=5,
        trials_path=trials_file,
        seed=42,
        source_label="synthetic_test_planted",
    )
    assert len(results) == 2
    assert results[0].when_above == "BUY"
    assert results[0].verdict == PASS_REPLAY_RSI
    assert results[0].holm_p < 0.05
    assert results[1].verdict != PASS_REPLAY_RSI

    spec = results[0].to_spec()
    assert spec.lifecycle == "PROBATION"
    assert spec.kind == "RULE"
    assert spec.symbols == ("SYN",)

    recorded = trials.read_trials(trials_file, strict=True)
    assert len(recorded) == 2
    assert all(row["source"] == "synthetic_test_planted" for row in recorded)
    assert all(row["n_candidates"] == 2 for row in recorded)
    assert all(row["bars"] == 521 and row["fingerprint"].startswith("sha256:") for row in recorded)

    # Re-running the same evaluation against the same tape must not double-record rows.
    screen_rule_candidates(
        {"SYN": _bars(prices)},
        candidates=cand,
        n_folds=6,
        min_oos_trades=5,
        trials_path=trials_file,
        seed=42,
        source_label="synthetic_test_planted",
    )
    assert len(trials.read_trials(trials_file, strict=True)) == 2


def test_a_weaker_out_of_sample_leg_alone_does_not_reject_a_significant_rule():
    """SYNTHETIC: a planted edge that is less than half as strong out of sample, and still significant.

    The gate used to reject it as OVERFIT. Removing that check was decided on 2026-12-25: in 400 searches
    with no signal it was not shown to stop false passes (docs/evidence/system-review-2026-12-24/).
    """
    rng = random.Random(69)
    returns = [rng.gauss(0.0, 0.01) for _ in range(520)]
    result = screen_rule_candidates(
        {"SYN": synthetic_bars(_bars([1.0] * 521), returns, 69, 0.8)},
        candidates=[{
            "signal": "z_score", "lookback": 5, "threshold_pct": 0.5, "when_above": "BUY",
            "when_below": "SELL", "quantity": 1, "confidence": 0.7,
        }],
        n_folds=6,
        min_oos_trades=5,
        seed=69,
        source_label="synthetic_test_degraded",
    )[0]
    assert result.oos_return_pct > 0.0 and result.holm_p < 0.05
    assert result.verdict == PASS_REPLAY_RSI


def test_holm_adjusts_across_family_and_calibration_separates_null_from_signal():
    """SYNTHETIC calibration: null false-positive rate stays low while signal recovers."""
    rng = random.Random(19)
    # Synthetic return series (~4 trading years -> ~400 OOS days) for E1/E2 calibration
    prices = [100.0]
    for _ in range(1000):
        prices.append(max(1.0, prices[-1] * (1.0 + rng.gauss(0.0003, 0.012))))
    cal = calibrate_null_and_signal(_bars(prices), null_runs=15, signal_runs=15, seed=77)
    assert cal["e1_rate"] <= 0.15
    assert cal["e2_rate"] >= 0.70
    assert cal["e2_rate"] > cal["e1_rate"]
