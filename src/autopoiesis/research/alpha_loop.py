"""One portfolio that learns how much to trust each signal, judged on what it earns afterwards. Research only.

Single signals of realistic size cannot be told from zero in four years. This holds all of them together,
moves weight between them once a month from their own past returns, and is judged as a whole: however often
it changes itself, what is tested is one series of returns it could have earned.

The learner. Each signal is a portfolio of one dollar gross with common risk removed (`breadth.neutral_weights`).
Its mean return has a normal prior, the same for every signal. Past returns update the prior, with the risk the
signals share taken into account, so two copies of one idea are not counted twice. What the signal pays to trade
is known and taken off. The weights are the best mix under these beliefs, none below zero: a signal that stops
paying falls to nothing by itself. When no signal is worth its cost the portfolio holds nothing.

Timing. Weights set for session `t` read returns strictly before `t - breadth.DELAY`, like the scores.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from autopoiesis.research import breadth, formula

Array = Any


@dataclass(frozen=True)
class Learner:
    prior_pct: float = 1.0     # a year, per dollar held, before cost: about half of what published signals reported
    prior_sd_pct: float = 2.0
    shrink: float = 0.5        # how far shared risk between signals is pulled towards none
    learn: bool = True         # False keeps the prior: the same portfolio without learning
    cost: float = breadth.COST


@dataclass
class Step:
    """The positions of every signal from one weekly reset to the next."""

    t: int
    stop: int
    month: tuple[int, int]
    cols: Array
    weights: Array   # members by signals, each column one dollar gross
    scores: Array    # members by signals
    returns: Array   # sessions by signals
    traded: Array    # dollars each signal traded at this reset


ScoreAll = Callable[[breadth.Panel, int, Array], Array]


def positions(panel: breadth.Panel, score_all: ScoreAll, start: int, end: int,
              bases: dict[int, tuple[Array, Array]] | None = None, pace: float = 1.0, even_risk: bool = False) -> list[Step]:
    """Every signal's neutral portfolio at each weekly reset. `score_all` gives members by signals.

    With `pace` below one each reset goes only that part of the way from what is held to the new weights. With `even_risk` a
    company is held for its score over its volatility, so that a few wild ones do not decide the result.
    """
    if start < breadth.LOOKBACK + breadth.DELAY:
        raise ValueError(f"the first session needs {breadth.LOOKBACK + breadth.DELAY} sessions of history, it has {start}")
    steps: list[Step] = []
    previous: Array = None
    for t in range(start, end, breadth.EVERY):
        u = t - breadth.DELAY
        if bases is not None and u in bases:
            cols, basis = bases[u]
        else:
            cols = breadth.eligible(panel, u)
            basis = breadth.exposures(panel, u, cols)
            if bases is not None:
                bases[u] = (cols, basis)
        z = score_all(panel, u, cols)
        if even_risk:
            v = panel.returns[u - 63:u][:, cols].std(axis=0)
            v = np.maximum(v, np.median(v) / 2)[:, None]
            q = np.linalg.qr(basis / v)[0]
            w = (z - q @ (q.T @ z)) / v
        else:
            w = z - basis @ (basis.T @ z)
        gross = np.abs(w).sum(axis=0)
        w = np.where(gross > 1e-9, w / np.maximum(gross, 1e-9), 0.0)
        if pace < 1 and previous is not None:
            w = pace * w + (1 - pace) * previous[cols]
            w /= np.maximum(np.abs(w).sum(axis=0), 1e-9)
        stop = min(end, t + breadth.EVERY)
        full = np.zeros((len(panel.symbols), z.shape[1]))
        full[cols] = w
        traded = np.abs(full - (0.0 if previous is None else previous)).sum(axis=0)
        previous = full
        day = panel.calendar[t]
        steps.append(Step(t, stop, (day.year, day.month), cols, w, z, panel.returns[t:stop][:, cols] @ w, traded))
    return steps


def best_mix(mean: Array, cov: Array) -> Array:
    """The non-negative weights that maximise `mean . a - a . cov . a / 2`, summing to one, or all zero."""
    a: Array = np.zeros(len(mean))
    for _ in range(1000):
        before = a.copy()
        for k in range(len(a)):
            a[k] = max(0.0, (mean[k] - cov[k] @ a + cov[k, k] * a[k]) / cov[k, k])
        if np.abs(a - before).max() <= 1e-9 * max(1e-12, np.abs(a).max()):
            break
    total = a.sum()
    return a / total if total > 0 else a


def beliefs(past: Array, traded_per_day: Array, how: Learner) -> Array:
    """Weights on the signals from their past daily returns."""
    live = past.std(axis=0) > 1e-9
    out = np.zeros(past.shape[1])
    if not live.any():
        return out
    x = past[:, live]
    cov: Array = np.cov(x, rowvar=False).reshape(x.shape[1], x.shape[1])
    cov = (1 - how.shrink) * cov + how.shrink * np.diag(np.diag(cov))
    mean = np.full(x.shape[1], how.prior_pct / 25200)
    if how.learn:
        before = np.eye(len(mean)) / (how.prior_sd_pct / 25200) ** 2
        seen = len(x) * np.linalg.inv(cov)
        mean = np.linalg.solve(before + seen, before @ mean + seen @ x.mean(axis=0))
    out[live] = best_mix(mean - how.cost * traded_per_day[live], cov)
    return out


def combine(steps: Sequence[Step], names: int, judged_from: int, how: Learner | None = None,
            planted: Array | None = None, believe: Callable[[Array, Array, Learner], Array] | None = None,
            before: Array | None = None) -> dict[str, Any]:
    """Daily return after cost from session `judged_from`, re-weighting at the first reset of each month.

    `believe` turns the past into weights in place of `beliefs`.
    `before` holds the signals' daily returns of an earlier period that ended before the first step; learning goes on from them.
    `planted` is a SYNTHETIC yearly return per unit of each signal's score, for calibration only.
    """
    how = how or Learner()
    first, last = steps[0].t, steps[-1].stop
    past = np.concatenate([s.returns for s in steps])
    extra = [np.zeros(s.scores.shape[0]) if planted is None else s.scores @ planted / 252 for s in steps]
    if planted is not None:
        past = past + np.concatenate([np.tile(s.weights.T @ e, (s.stop - s.t, 1)) for s, e in zip(steps, extra, strict=True)])
    gross, cost = np.zeros(last - first), np.zeros(last - first)
    held, mix, month, history = np.zeros(names), np.zeros(past.shape[1]), None, []
    for i, s in enumerate(steps):
        if s.t < judged_from:
            continue
        if s.month != month:
            month = s.month
            known = s.t - breadth.DELAY - first  # rows of `past` that end before the last bar read
            done = steps[:i]
            seen = past[:known] if before is None else np.concatenate([before, past[:known]])
            mix = (believe or beliefs)(seen, np.sum([d.traded for d in done], axis=0) / (s.t - first), how)
            history.append((s.t, mix))
        w = s.weights @ mix
        size = np.abs(w).sum()
        w = w / size if size > 1e-9 else w * 0.0
        full = np.zeros(names)
        full[s.cols] = w
        cost[s.t - first] = how.cost * np.abs(full - held).sum()
        held = full
        gross[s.t - first:s.stop - first] = _returns(s, mix, size) + float(w @ extra[i])
    cut = next(s.t for s in steps if s.t >= judged_from) - first
    return {"gross": gross[cut:], "net": (gross - cost)[cut:], "weights": history, "start": cut + first, "past": past}


def _returns(s: Step, mix: Array, size: float) -> Array:
    return s.returns @ mix / size if size > 1e-9 else np.zeros(s.stop - s.t)


def verdict(net: Array) -> dict[str, float]:
    half = len(net) // 2
    return {**breadth.judge(net), "first_half_pct": float(net[:half].mean()) * 25200, "second_half_pct": float(net[half:].mean()) * 25200}


def signal_scores(signals: Sequence[dict[str, Any] | formula.Formula]) -> ScoreAll:
    def score_all(panel: breadth.Panel, u: int, cols: Array) -> Array:
        known = formula.Known(panel, u, cols)
        return np.column_stack([formula.score(s, known) if isinstance(s, formula.Formula) else breadth.score(panel, s, u, cols) for s in signals])
    return score_all


def random_scores(rng: Any, names: int, count: int, keep: float = 0.9 ** (breadth.EVERY / 21)) -> ScoreAll:
    """`count` persistent scores that know nothing. SYNTHETIC."""
    state = {"x": rng.standard_normal((names, count))}

    def score_all(panel: breadth.Panel, u: int, cols: Array) -> Array:
        state["x"] = keep * state["x"] + (1 - keep * keep) ** 0.5 * rng.standard_normal((names, count))
        return np.column_stack([breadth.normal_scores(state["x"][cols, k]) for k in range(count)])
    return score_all
