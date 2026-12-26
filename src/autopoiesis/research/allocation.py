"""Backtests of fund portfolios, and of tuning them on history (research only; no broker).

Three things decide whether such a backtest means anything, and each has one function here:

- `simulate` never lets a decision see the price it trades at. Weights come from closes up to a month's last
  session, trade one session later, pay for every dollar traded, and earn the T-bill rate on what is not invested.
- `market_alpha` asks what is left after the market's own return, with an interval from blocks of sessions.
- `walk_forward` scores the act of tuning. Each year it picks the setting that looked best on earlier years only,
  so the joined result is what an account that kept re-optimising would have earned.
"""

from __future__ import annotations

import csv
import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

Array = np.ndarray
#: A fund needs a year of closes before it may be held.
MIN_CLOSES = 253
VOL_SESSIONS = 63
BLOCK = 21
DRAWS = 4000
SEED = 20261226


@dataclass(frozen=True)
class Prices:
    """Closes on one calendar (NaN before a fund exists) and the T-bill return of each session."""

    days: tuple[date, ...]
    names: tuple[str, ...]
    close: Array
    bill: Array

    def pick(self, names: Sequence[str]) -> Prices:
        return Prices(self.days, tuple(names), self.close[:, [self.names.index(n) for n in names]], self.bill)

    def returns(self) -> Array:
        out = np.zeros_like(self.close)
        out[1:] = np.nan_to_num(self.close[1:] / self.close[:-1] - 1)
        return out


def read_series(path: Path, last: date) -> dict[date, float]:
    """A `date,value` file, cut at `last`: later rows are never returned to a caller."""
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))[1:]
    return {d: float(v) for d, v in ((date.fromisoformat(r[0]), r[1]) for r in rows) if d <= last}


def load_prices(folder: Path, names: Sequence[str], calendar: str, bill: str, last: date) -> tuple[Prices, str]:
    """The named funds on the sessions of `calendar`, gaps filled forward, and a digest of the files read."""
    series = {n: read_series(folder / f"{n}.csv", last) for n in {*names, calendar, bill}}
    days = tuple(sorted(series[calendar]))
    close = np.full((len(days), len(names)), np.nan)
    for j, name in enumerate(names):
        seen = np.nan
        for i, day in enumerate(days):
            seen = series[name].get(day, seen)
            close[i, j] = seen
    missing = [d for d in days if d not in series[bill]]
    if missing:
        raise ValueError(f"{bill} has no rate for {len(missing)} sessions, first {missing[0]}")
    digest = hashlib.sha256()
    for name in sorted(series):
        digest.update(name.encode() + hashlib.sha256((folder / f"{name}.csv").read_bytes()).digest())
    return Prices(days, tuple(names), close, np.array([series[bill][d] for d in days])), digest.hexdigest()


def rule_weights(close: Array, bill: Array, rule: Mapping[str, Any]) -> Array:
    """Weights from closes up to and including the last row given. The caller passes nothing later.

    `look`/`skip`: rank on the return from `look` to `skip` sessions back. `best`: hold this many (0 is all, a share
    below 1 is that part of the eligible, at least two). `filter`: a holding whose own return is not above T-bills
    goes to T-bills. `weight`: "equal" or "inv_vol".
    """
    look, skip = int(rule["look"]), int(rule.get("skip", 0))
    held = np.zeros(close.shape[1])
    eligible = (~np.isnan(close)).sum(0) >= max(MIN_CLOSES, look + 1)
    if not eligible.any():
        return held
    score = np.full(close.shape[1], -9.0)
    score[eligible] = close[-1 - skip, eligible] / close[-1 - look, eligible] - 1
    best = rule.get("best", 0)
    count = int(eligible.sum()) if best == 0 else max(2, round(best * eligible.sum())) if best < 1 else int(best)
    chosen = np.argsort(-score, kind="stable")[:count]
    chosen = chosen[eligible[chosen]]
    if rule.get("weight", "equal") == "inv_vol":
        tail = close[-VOL_SESSIONS - 1:, chosen]
        inverse = 1 / np.maximum((tail[1:] / tail[:-1] - 1).std(0), 1e-5)
        held[chosen] = inverse / inverse.sum()
    else:
        held[chosen] = 1 / len(chosen)
    if rule.get("filter"):
        end = len(bill) - skip
        held[score <= np.prod(1 + bill[end - (look - skip):end]) - 1] = 0.0
    return held


def simulate(prices: Prices, weigh: Callable[[int], Array], first: int, cost: float) -> tuple[Array, float, float]:
    """Daily net returns from session `first`, one-way turnover a year, and the mean invested share.

    `weigh(i)` is asked on the last session of each month and may use rows up to `i`. Its weights are traded at the
    close of `i + 1`, so the first return they earn is that of `i + 2`.
    """
    moves, months = prices.returns(), [(d.year, d.month) for d in prices.days]
    ends = [i for i in range(len(months) - 1) if months[i] != months[i + 1]]
    before = [i for i in ends if i < first]
    if not before:
        raise ValueError("no month end before the first session")
    pending: Array | None = None
    held, out, invested, traded = np.zeros(prices.close.shape[1]), [], [], 0.0
    month_end = set(ends)
    for i in range(before[-1], len(months)):
        gain = held @ moves[i] + (1 - held.sum()) * prices.bill[i]
        held = held * (1 + moves[i]) / (1 + gain)
        paid = 0.0
        if pending is not None:
            turn = np.abs(pending - held).sum()
            paid, traded, held, pending = cost * turn, traded + turn / 2, pending.copy(), None
        if i in month_end:
            pending = weigh(i)
        if i >= first:
            out.append(gain - paid)
            invested.append(held.sum())
    return np.array(out), traded / len(out) * 252, float(np.mean(invested))


def run_rule(prices: Prices, book: Mapping[str, Any], first: int, cost: float) -> tuple[Array, float, float]:
    """`fixed` holdings (share of the account by name) beside a rule that runs the rest over `assets`."""
    fixed = dict(book.get("fixed", {}))
    assets = list(book.get("assets", []))
    part = prices.pick(assets)
    share = 1 - sum(fixed.values())
    constant = np.array(list(fixed.values()))

    def weigh(i: int) -> Array:
        rest = rule_weights(part.close[:i + 1], part.bill[:i + 1], book["rule"]) if assets else np.zeros(0)
        return np.concatenate([constant, share * rest])

    return simulate(prices.pick([*fixed, *assets]), weigh, first, cost)


def market_alpha(excess: Array, market: Array, *, draws: int = DRAWS, seed: int = SEED) -> dict[str, float]:
    """Yearly alpha in percent of returns over T-bills, against the market's, with a 95% interval and p-value."""
    n = len(excess)
    beta = float(np.cov(excess, market)[0, 1] / market.var(ddof=1))
    alpha = float((excess.mean() - beta * market.mean()) * 25200)
    rng, found = np.random.default_rng(seed), []
    for _ in range(8):
        rows = ((rng.integers(0, n, (draws // 8, n // BLOCK + 1))[:, :, None] + np.arange(BLOCK)) % n).reshape(draws // 8, -1)[:, :n]
        x, m = excess[rows], market[rows]
        mean = m.mean(1, keepdims=True)
        slope = ((x - x.mean(1, keepdims=True)) * (m - mean)).mean(1) / m.var(1)
        found.append((x.mean(1) - slope * mean[:, 0]) * 25200)
    sample = np.concatenate(found)
    return {"alpha_pct": alpha, "beta": beta, "low_pct": float(np.quantile(sample, .025)),
            "high_pct": float(np.quantile(sample, .975)),
            "p": float(min(1.0, 2 * min((sample <= 0).mean(), (sample >= 0).mean())))}


def controlled_alpha(excess: Array, factors: Array) -> dict[str, float]:
    """Yearly alpha in percent and its t-value after removing several factors at once. Reported, never judged."""
    x = np.column_stack([np.ones(len(excess)), factors])
    fit = np.linalg.lstsq(x, excess, rcond=None)[0]
    left = excess - x @ fit
    error = (left.var() * np.linalg.inv(x.T @ x)[0, 0]) ** .5
    return {"alpha_pct": float(fit[0] * 25200), "t": float(fit[0] / error)}


def alpha_t(excess: Array, market: Array) -> float:
    left = excess - np.cov(excess, market)[0, 1] / market.var(ddof=1) * market
    return float(left.mean() / left.std() * len(left) ** .5) if left.std() > 0 else 0.0


def walk_forward(excess: Array, market: Array, years: Array, first_year: int) -> tuple[Array, list[int]]:
    """Per session from `first_year`, the column picked for its year, and the picks.

    A year's pick is the column with the highest alpha t-value over all sessions of earlier years.
    """
    picks, column = [], np.empty(len(years), int)
    for year in range(first_year, int(years.max()) + 1):
        past = years < year
        if past.sum() < MIN_CLOSES:
            raise ValueError(f"{year} has less than a year of history before it")
        picks.append(int(np.argmax([alpha_t(excess[past, j], market[past]) for j in range(excess.shape[1])])))
        column[years == year] = picks[-1]
    return column[years >= first_year], picks


def describe(returns: Array, bill: Array) -> dict[str, float]:
    excess, wealth = returns - bill, np.cumprod(1 + returns)
    peak = np.maximum.accumulate(np.concatenate([[1.0], wealth]))[1:]
    return {"yearly_pct": float((wealth[-1] ** (252 / len(returns)) - 1) * 100),
            "sharpe": float(excess.mean() / excess.std() * 252 ** .5) if excess.std() > 0 else 0.0,
            "worst_fall_pct": float((wealth / peak - 1).min() * 100)}
