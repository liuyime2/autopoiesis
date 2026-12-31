"""From a view on every company to what the account may hold: at most 60 names, bought and never sold short. Research only.

`choose` turns the view into weights. `follow` holds them by the live rule of `autopoiesis.basket` (whole shares, a fixed pool, no
trade inside the band), trading at the open of the reset. It is written apart from the live code on purpose: `tools/rounds.py` runs
the same weeks through the real daemon and compares the two.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from autopoiesis.basket import BAND, TICKER
from autopoiesis.research import breadth

Array = Any
FACTORS = 10  # principal components of the risk the companies share


#: Dollars the account may be down in a day before it stops buying: the live `max_daily_loss`.
STOP = 500.0


@dataclass(frozen=True)
class Rule:
    way: str = "top"       # "top": the best names in equal parts; "matched": the best mix at a set distance from the market
    names: int = 60
    buffer: float = 1.5    # "top": a held name stays while it ranks inside this many times `names`
    apart_pct: float = 6.0 # "matched": the yearly volatility of the difference to the members held by dollar volume
    most: float = 0.05     # "matched": the largest weight of a name
    pool: float = 30_000.0


def allowed(panel: breadth.Panel, u: int, cols: Array, rule: Rule) -> Array:
    """Names the live account can hold: still traded, a ticker the targets file takes, $5 or more, and a share that fits an equal part.

    The price is the one of that day where the panel has it: an adjusted one is lower for a company that split later, which few losers do.
    """
    price = panel.price_floor[u - 1, cols]
    return np.array([bool(TICKER.match(panel.symbols[c])) for c in cols]) & panel.has[u - 1, cols] & (price >= 5.0) & (price <= rule.pool / rule.names)


def choose(panel: breadth.Panel, u: int, cols: Array, view: Array, held: Mapping[int, float], rule: Rule) -> dict[int, float]:
    """Weights by column that sum to one, or nothing when there is no view. Reads bars strictly before `u`."""
    if not np.abs(view).max(initial=0.0) > 0:
        return {}
    ok = allowed(panel, u, cols, rule)
    if rule.way == "top":
        order = np.flatnonzero(ok)[np.argsort(-view[ok], kind="stable")]
        near = order[:int(rule.names * rule.buffer)]
        keep = [i for i in near if cols[i] in held][:rule.names]
        taken = set(keep)
        keep += [i for i in order if i not in taken][:rule.names - len(keep)]
        return {int(cols[i]): 1.0 / len(keep) for i in keep}
    if rule.way != "matched":
        raise ValueError(f"unknown way {rule.way!r}")
    y = panel.returns[u - breadth.LOOKBACK:u][:, cols]
    y = y - y.mean(axis=0)
    _, s, vt = np.linalg.svd(y, full_matrices=False)
    load = vt[:FACTORS].T * s[:FACTORS] / len(y) ** 0.5 * 252 ** 0.5
    alone = np.maximum(y.var(axis=0) * 252 - (load ** 2).sum(axis=1), 1e-3)
    size = np.median(panel.dollar[u - 63:u][:, cols], axis=0)
    market = size / size.sum()
    w = _mix(view, load, alone, market, ok, rule)
    few = np.zeros(len(cols), bool)
    few[np.argsort(-w, kind="stable")[:rule.names]] = True
    w = _mix(view, load, alone, market, ok & few, rule)
    return {int(cols[i]): float(w[i]) for i in np.flatnonzero(w * rule.pool >= panel.filled[u - 1, cols] / 2)}


def _mix(view: Array, load: Array, alone: Array, market: Array, ok: Array, rule: Rule) -> Array:
    """The weights with the highest view at no more than `apart_pct` from the market, or the nearest to the market there are."""
    low, high, best = 0.0, 0.5, _solve(0.0 * view, load, alone, market, ok, rule.most)
    unit, w = view / np.abs(view).max(), best
    for _ in range(9):
        mid = (low + high) / 2
        w = _solve(mid * unit, load, alone, market, ok, rule.most, w[ok])
        d = w - market
        if (float(((d @ load) ** 2).sum()) + float((alone * d * d).sum())) ** 0.5 * 100 <= rule.apart_pct:
            low, best = mid, w
        else:
            high = mid
    return best


def _solve(gain: Array, load: Array, alone: Array, market: Array, ok: Array, most: float, begin: Array = None) -> Array:
    """Maximise `gain . w` less half the variance of `w - market`, by accelerated projected steps."""
    g, f, d, b = gain[ok], load[ok], alone[ok], market[ok]
    away = load.T @ market
    step = 1.0 / (float(np.linalg.norm(f, 2)) ** 2 + float(d.max()))
    w = z = _onto(b, most) if begin is None else begin
    speed = 1.0
    for _ in range(200):
        new = _onto(z + step * (g - f @ (f.T @ z - away) - d * (z - b)), most)
        faster = (1 + (1 + 4 * speed * speed) ** 0.5) / 2
        z = new + (speed - 1) / faster * (new - w)
        done = float(np.abs(new - w).max()) < 1e-6
        w, speed = new, faster
        if done:
            break
    out = np.zeros(len(gain))
    out[ok] = w
    return out


def _onto(x: Array, most: float) -> Array:
    """The nearest weights between nothing and `most` that sum to one."""
    if len(x) * most < 1:
        raise ValueError(f"{len(x)} names of at most {most:.0%} cannot fill the pool")
    low, high = float(x.min()) - 1.0, float(x.max())
    cut = high - most
    for _ in range(50):  # Newton's step, kept inside the interval that holds the answer
        y = np.minimum(np.maximum(x - cut, 0.0), most)
        over = float(y.sum()) - 1.0
        if abs(over) < 1e-10:
            break
        low, high = (cut, high) if over > 0 else (low, cut)
        free = int(np.count_nonzero((y > 0) & (y < most)))
        cut = cut + over / free if free else (low + high) / 2
        if not low < cut < high:
            cut = (low + high) / 2
    return y


@dataclass
class Held:
    first: int
    pnl: Array                     # dollars a session, after `slip` on every trade
    invested: Array                # dollars in shares at the close before each session
    shares: list[dict[int, int]]   # after each reset
    traded: Array                  # dollars a session


def follow(panel: breadth.Panel, plan: Sequence[tuple[int, Mapping[int, float]]], end: int, pool: float, slip: float,
           rest: Array = None) -> Held:
    """Hold the plan by the live rule from its first reset to session `end`, trading at the open.

    `rest` is what the rest of the account gains, in dollars, between the close before each session and its open. When the account is down
    by `STOP` at the open the live risk limit lets it sell and not buy, so what was to be bought waits for the next session.
    """
    first = plan[0][0]
    out = Held(first, np.zeros(end - first), np.zeros(end - first), [], np.zeros(end - first))
    have: dict[int, int] = {}
    todo = dict(plan)
    weights: Mapping[int, float] = {}
    waiting: set[int] = set()
    for t in range(first, end):
        before, close = panel.filled[t - 1], panel.filled[t]
        price = np.where(np.isfinite(panel.open[t]), panel.open[t], before)
        out.invested[t - first] = sum(q * before[c] for c, q in have.items())
        pnl = sum(q * (price[c] - before[c]) for c, q in have.items())
        stopped = rest is not None and pnl + rest[t - first] <= -STOP
        if t in todo:
            weights = todo[t]
            due = set(have) | set(weights)
        else:
            due = waiting
        total, waiting = sum(weights.values()), set()
        for c in sorted(due):
            budget = pool * weights.get(c, 0.0) / total if total else 0.0
            want, now = round(budget / price[c]), have.get(c, 0)
            if not want and not panel.has[t, c]:  # bought out or delisted: paid at its last price, and nobody sells it
                have.pop(c, None)
                continue
            if want == now or not panel.has[t, c] or (want > 0 and abs(want - now) * price[c] <= BAND * budget):
                continue
            if want > now and stopped:
                waiting.add(c)
                continue
            out.traded[t - first] += abs(want - now) * price[c]
            have[c] = want
            if not want:
                del have[c]
        if t in todo:
            out.shares.append(dict(have))
        elif due:
            out.shares[-1] = dict(have)
        pnl += sum(q * (close[c] - price[c]) for c, q in have.items())
        out.pnl[t - first] = pnl - slip * out.traded[t - first]
    return out


def beyond(held: Held, market: Array) -> tuple[Array, float]:
    """What is left of the daily return on the dollars at work after the market risk taken, and that risk (beta)."""
    lead = ahead(held, market)
    beta = 1.0 + float(np.cov(lead, market)[0, 1] / market.var(ddof=1))
    return lead - (beta - 1.0) * market, beta


def ahead(held: Held, market: Array) -> Array:
    """Daily return above the market on the dollars that were invested. `market` is its return in the same sessions."""
    at_work = np.maximum(held.invested, 1.0)
    return np.where(held.invested > 0, (held.pnl - held.invested * market) / at_work, 0.0)
