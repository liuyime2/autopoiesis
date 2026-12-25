"""Replay-driven Recursive Self-Improvement (RSI) candidate discovery & statistical screen.

Closes the gap between candidate proposal and live probation:
- Never invents prices: reads real cached historical bars (via `autopoiesis.replay`).
- Zero train/serve skew: evaluates `RULE` specs with `autopoiesis.research.backtest`
  (which calls the exact production `rule_signal`).
- Controls selection bias and market drift: evaluates walk-forward out-of-sample
  returns against an exposure-matched buy-and-hold benchmark via paired block
  bootstrap and Holm family-wise p-value adjustment.
- Records every trial (pass and fail) to `research_trials.jsonl`; never promotes to
  `ACTIVE` and never bypasses `Guardian`.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from autopoiesis.models import RULE_SIGNALS, StrategySpec
from autopoiesis.regime import Bar
from autopoiesis.research.backtest import (
    DEFAULT_COMMISSION_PCT,
    DEFAULT_SLIPPAGE_PCT,
    RuleDecision,
    run_backtest,
)
from autopoiesis.research.driver import dataset_fingerprint
from autopoiesis.research.statistics import holm_adjust, paired_block_bootstrap
from autopoiesis.research.trials import read_trials, record_trial
from autopoiesis.research.walk_forward import run_walk_forward

PASS_REPLAY_RSI = "PASSES_REPLAY_RSI"
REJECT_INSUFFICIENT = "INSUFFICIENT"
REJECT_OVERFIT = "OVERFIT"
REJECT_NO_EDGE = "NO_EDGE"
REJECT_FRAGILE = "FRAGILE"
REJECT_NOT_SIGNIFICANT = "NOT_SIGNIFICANT"


@dataclass(frozen=True)
class CandidateEvaluation:
    """Statistical evaluation of one RULE candidate over real or labelled synthetic bars."""

    strategy_id: str
    symbol: str
    signal: str
    lookback: int
    threshold_pct: float
    when_above: str
    when_below: str
    oos_return_pct: float
    oos_trades: int
    oos_mean_excess: float
    oos_ci_low: float
    oos_ci_high: float
    p_two_sided: float
    holm_p: float
    wf_verdict: str
    verdict: str
    bars: int = 0
    fingerprint: str = ""
    parameters: dict[str, Any] = field(default_factory=dict)

    def to_spec(self, *, max_position_value: float = 5000.0) -> StrategySpec:
        return StrategySpec(
            strategy_id=self.strategy_id,
            name=f"RSI {self.symbol} {self.signal} ({self.lookback})",
            kind="RULE",
            symbols=(self.symbol,),
            parameters=dict(self.parameters),
            max_position_value=max_position_value,
            enabled=True,
            lifecycle="PROBATION",
            created_at=datetime.now(tz=timezone.utc),
            rationale=(
                f"Replay RSI OOS {self.verdict}: oos_ret={self.oos_return_pct:+.3f}%, "
                f"trades={self.oos_trades}, holm_p={self.holm_p:.4f}, "
                f"excess_ci_low={self.oos_ci_low:+.6f}"
            ),
        )

    def trial_record(self, *, n_candidates: int, source: str = "real_bars") -> dict[str, Any]:
        return {
            "kind": "replay_rsi",
            "source": source,
            "strategy_id": self.strategy_id,
            "symbol": self.symbol,
            "signal": self.signal,
            "lookback": self.lookback,
            "threshold_pct": self.threshold_pct,
            "when_above": self.when_above,
            "when_below": self.when_below,
            "verdict": self.verdict,
            "wf_verdict": self.wf_verdict,
            "bars": self.bars,
            "fingerprint": self.fingerprint,
            "n_candidates": n_candidates,
            "oos_return_pct": round(self.oos_return_pct, 6),
            "oos_trades": self.oos_trades,
            "oos_mean_excess": round(self.oos_mean_excess, 8),
            "oos_ci_low": round(self.oos_ci_low, 8),
            "oos_ci_high": round(self.oos_ci_high, 8),
            "p_two_sided": round(self.p_two_sided, 6),
            "holm_p": round(self.holm_p, 6),
        }


def bar_returns_from_decisions(
    bars: Sequence[Bar],
    decisions: Sequence[RuleDecision],
    *,
    commission_pct: float = DEFAULT_COMMISSION_PCT,
    slippage_pct: float = DEFAULT_SLIPPAGE_PCT,
) -> tuple[list[float], list[float]]:
    """Convert rule decisions into (strategy_bar_returns, exposure_matched_bh_returns).

    Position decided at bar `i` earns the return from bar `i` to `i + 1`, so there is zero
    look-ahead. Costs (`commission_pct + slippage_pct`) are charged whenever the signed unit
    position changes. The exposure-matched benchmark holds the asset at the strategy's own
    average active fraction `sum(|pos|) / T`, matching `gate_calibration.breadth_run`.
    """
    n = min(len(bars), len(decisions))
    if n < 2:
        return [], []
    positions: list[int] = []
    pos = 0
    for i in range(n - 1):
        act = decisions[i].action
        if act == "BUY" and pos == 0:
            pos = 1
        elif act == "SELL" and pos > 0:
            pos = 0
        positions.append(pos)

    cost_rate = (commission_pct + slippage_pct) / 100.0
    asset_rets: list[float] = []
    strat_rets: list[float] = []
    prev_pos = 0
    for i, held in enumerate(positions):
        p0, p1 = bars[i].price, bars[i + 1].price
        r = (p1 / p0 - 1.0) if p0 > 0 else 0.0
        turn = abs(held - prev_pos)
        asset_rets.append(r)
        strat_rets.append(held * r - cost_rate * turn)
        prev_pos = held

    active_frac = sum(abs(p) for p in positions) / len(positions)
    bench_rets = [active_frac * r for r in asset_rets]
    return strat_rets, bench_rets


def default_rule_grid(
    signals: Sequence[str] = RULE_SIGNALS,
    lookbacks: Sequence[int] = (5, 20, 60),
) -> list[dict[str, Any]]:
    """Structured parameter grid across the supported RULE_SIGNALS."""
    out: list[dict[str, Any]] = []
    for sig in signals:
        thresholds = (0.5, 1.0, 2.0) if sig in {"z_score", "vol_adj_return"} else (0.5, 1.5, 3.0)
        for lb in lookbacks:
            for th in thresholds:
                for wa, wb in (("BUY", "SELL"), ("SELL", "BUY")):
                    out.append({
                        "signal": sig,
                        "lookback": lb,
                        "threshold_pct": th,
                        "when_above": wa,
                        "when_below": wb,
                        "quantity": 1,
                        "confidence": 0.7,
                    })
    return out


def screen_rule_candidates(
    bars_by_symbol: dict[str, Sequence[Bar]],
    *,
    candidates: Sequence[dict[str, Any]] | None = None,
    n_folds: int = 8,
    min_oos_trades: int = 10,
    commission_pct: float = DEFAULT_COMMISSION_PCT,
    slippage_pct: float = DEFAULT_SLIPPAGE_PCT,
    trials_path: Path | None = None,
    seed: int = 20261127,
    source_label: str = "real_bars",
) -> list[CandidateEvaluation]:
    """Evaluate RULE candidates on walk-forward OOS bars + exposure-matched bootstrap."""
    grid = list(candidates) if candidates is not None else default_rule_grid()
    raw_entries: list[dict[str, Any]] = []

    for symbol, bars in sorted(bars_by_symbol.items()):
        if len(bars) < 60:
            continue
        fp = dataset_fingerprint(bars)
        n_bars = len(bars)
        split = max(30, int(n_bars * 0.6))
        oos_bars = list(bars[split:])
        for params in grid:
            sig = str(params["signal"])
            lb = int(params["lookback"])
            th = float(params["threshold_pct"])
            wa = str(params["when_above"])
            wb = str(params["when_below"])
            mode = "trend" if wa == "BUY" else "rev"
            sid = f"rsi-{symbol.lower()}-{sig}-{mode}-lb{lb}-th{str(th).replace('.', 'p')}"

            wf = run_walk_forward(
                bars,
                strategy_id=sid,
                kind="RULE",
                parameters=dict(params),
                n_folds=n_folds,
                trials=1,
                commission_pct=commission_pct,
                slippage_pct=slippage_pct,
            )
            wf_code = wf.verdict().split(":", 1)[0]

            # Exposure-matched block bootstrap strictly on the out-of-sample tail segment
            oos_bt = run_backtest(
                oos_bars,
                strategy_id=sid,
                kind="RULE",
                parameters=dict(params),
                commission_pct=commission_pct,
                slippage_pct=slippage_pct,
            )
            strat_r, bench_r = bar_returns_from_decisions(
                oos_bars,
                oos_bt.decisions,
                commission_pct=commission_pct,
                slippage_pct=slippage_pct,
            )
            strat_r_3x, _ = bar_returns_from_decisions(
                oos_bars,
                oos_bt.decisions,
                commission_pct=commission_pct * 3,
                slippage_pct=slippage_pct * 3,
            )
            boot = paired_block_bootstrap(
                bench_r, strat_r, block_size=5, n_boot=500, seed=seed,
            )
            oos_3x_excess = (
                sum(s - b for s, b in zip(strat_r_3x, bench_r, strict=True)) / len(bench_r)
                if bench_r
                else 0.0
            )
            raw_entries.append({
                "strategy_id": sid,
                "symbol": symbol,
                "signal": sig,
                "lookback": lb,
                "threshold_pct": th,
                "when_above": wa,
                "when_below": wb,
                "parameters": dict(params),
                "wf": wf,
                "wf_code": wf_code,
                "boot": boot,
                "oos_3x_excess": oos_3x_excess,
                "bars": n_bars,
                "fingerprint": fp,
            })

    if not raw_entries:
        return []

    adjusted = holm_adjust([float(e["boot"]["p_two_sided"]) for e in raw_entries])
    n_total = len(raw_entries)
    seen_trials = (
        {(r.get("strategy_id"), r.get("bars"), r.get("fingerprint")) for r in read_trials(trials_path)}
        if trials_path is not None
        else set()
    )
    results: list[CandidateEvaluation] = []

    for entry, holm_p in zip(raw_entries, adjusted, strict=True):
        wf = entry["wf"]
        wf_code = entry["wf_code"]
        boot = entry["boot"]
        oos_trades = wf.oos_trades
        oos_ret = wf.oos_return_pct
        ci_low = float(boot["ci_low"])
        mean_ex = float(boot["mean_diff"])
        p_raw = float(boot["p_two_sided"])
        # Exclude the short initial warmup fold (`train_bars < test_bars`) from the
        # aggregate degradation comparison so a 20-bar warmup spike cannot distort OOS vs IS.
        matched = [f for f in wf.folds if f.train_bars == f.test_bars] or wf.folds
        matched_is = sum(f.in_sample.return_pct for f in matched) / len(matched)
        matched_oos = sum(f.out_of_sample.return_pct for f in matched) / len(matched)
        degraded_folds = sum(1 for f in matched if f.degraded)
        agg_overfit = matched_is > 0.0 and matched_oos < matched_is * 0.5
        majority_degraded = bool(matched) and degraded_folds > len(matched) // 2
        stress_map = {s.scenario: s.survived for s in wf.stress}
        cost_fragile = not (
            stress_map.get("baseline_costs", True)
            and stress_map.get("costs_x3", True)
            and float(entry["oos_3x_excess"]) > 0.0
        )

        if wf.leakage_violations > 0:
            verdict = "BROKEN_LEAKAGE"
        elif oos_trades < min_oos_trades or not wf.folds:
            verdict = REJECT_INSUFFICIENT
        elif agg_overfit or majority_degraded:
            verdict = REJECT_OVERFIT
        elif oos_ret <= 0.0:
            verdict = REJECT_NO_EDGE
        elif cost_fragile:
            verdict = REJECT_FRAGILE
        elif not (holm_p < 0.05 and ci_low > 0.0 and mean_ex > 0.0):
            verdict = REJECT_NOT_SIGNIFICANT
        else:
            verdict = PASS_REPLAY_RSI

        ev = CandidateEvaluation(
            strategy_id=entry["strategy_id"],
            symbol=entry["symbol"],
            signal=entry["signal"],
            lookback=entry["lookback"],
            threshold_pct=entry["threshold_pct"],
            when_above=entry["when_above"],
            when_below=entry["when_below"],
            oos_return_pct=oos_ret,
            oos_trades=oos_trades,
            oos_mean_excess=mean_ex,
            oos_ci_low=ci_low,
            oos_ci_high=float(boot["ci_high"]),
            p_two_sided=p_raw,
            holm_p=holm_p,
            wf_verdict=wf_code,
            verdict=verdict,
            bars=int(entry["bars"]),
            fingerprint=str(entry["fingerprint"]),
            parameters=entry["parameters"],
        )
        results.append(ev)
        if trials_path is not None:
            key = (ev.strategy_id, ev.bars, ev.fingerprint)
            if key not in seen_trials:
                seen_trials.add(key)
                record_trial(
                    ev.trial_record(n_candidates=n_total, source=source_label),
                    path=trials_path,
                )

    results.sort(key=lambda r: (r.verdict == PASS_REPLAY_RSI, r.oos_mean_excess), reverse=True)
    return results


def synthetic_bars(
    bars: Sequence[Bar], demeaned: Sequence[float], rng_seed: int, inject_annual: float,
) -> list[Bar]:
    """SYNTHETIC: the demeaned returns shuffled, with a z-score continuation of `inject_annual` a year."""
    rng = random.Random(rng_seed)
    order = list(range(len(demeaned)))
    rng.shuffle(order)
    prices = [100.0]
    for perm_i in order:
        r = demeaned[perm_i]
        if inject_annual > 0.0 and len(prices) >= 6:
            window = prices[-6:-1]
            mu = sum(window) / 5.0
            sd = math.sqrt(sum((x - mu) ** 2 for x in window) / 5.0)
            if sd > 0:
                z = (prices[-1] - mu) / sd
                if z > 0.5:
                    r += inject_annual / 252.0
                elif z < -0.5:
                    r -= 0.5 * inject_annual / 252.0
        prices.append(max(1.0, prices[-1] * (1.0 + r)))
    return [Bar(bars[i].timestamp, prices[i]) for i in range(len(prices))]


def calibrate_null_and_signal(
    bars: Sequence[Bar],
    *,
    null_runs: int = 40,
    signal_runs: int = 40,
    seed: int = 20261127,
    inject_annual: float = 0.80,
) -> dict[str, Any]:
    """Synthetic E1/E2 check of the replay RSI gate on demeaned permuted & injected bars.

    The default planted edge is 80% a year, far above any edge a real strategy is likely to have, so
    the default recovery rate is not the gate's power at a realistic size.

    SYNTHETIC: built strictly for gate calibration, never trading evidence.
    """
    if len(bars) < 120:
        raise ValueError("need at least 120 bars for calibration")
    raw_rets = [bars[i].price / bars[i - 1].price - 1.0 for i in range(1, len(bars)) if bars[i - 1].price > 0]
    mean_r = sum(raw_rets) / len(raw_rets)
    demeaned = [r - mean_r for r in raw_rets]

    candidate = [{
        "signal": "z_score",
        "lookback": 5,
        "threshold_pct": 0.5,
        "when_above": "BUY",
        "when_below": "SELL",
        "quantity": 1,
        "confidence": 0.7,
    }]

    e1_passes = 0
    for i in range(null_runs):
        syn = synthetic_bars(bars, demeaned, seed + i, 0.0)
        res = screen_rule_candidates(
            {"SYN": syn},
            candidates=candidate,
            n_folds=6,
            min_oos_trades=5,
            seed=seed + i,
            source_label="synthetic_e1_null",
        )
        if res and res[0].verdict == PASS_REPLAY_RSI:
            e1_passes += 1

    e2_passes = 0
    for i in range(signal_runs):
        syn = synthetic_bars(bars, demeaned, seed + 10_000 + i, inject_annual)
        res = screen_rule_candidates(
            {"SYN": syn},
            candidates=candidate,
            n_folds=6,
            min_oos_trades=5,
            seed=seed + 10_000 + i,
            source_label="synthetic_e2_signal",
        )
        if res and res[0].verdict == PASS_REPLAY_RSI:
            e2_passes += 1

    return {
        "label": "SYNTHETIC E1/E2 calibration for replay_rsi gate",
        "e1_null_runs": null_runs,
        "e1_false_positives": e1_passes,
        "e1_rate": e1_passes / null_runs if null_runs else 0.0,
        "e2_inject_annual": inject_annual,
        "e2_signal_runs": signal_runs,
        "e2_recoveries": e2_passes,
        "e2_rate": e2_passes / signal_runs if signal_runs else 0.0,
    }
