"""Judge a signal on every member at once, with common risk removed. Research only.

The single-symbol search finds a planted edge of 5% a year 8% of the time. The same edge, scored
across 500 members with the market and the main common factors taken out, is found 99% of the time
(`docs/evidence/system-review-2026-12-24/results/c7.txt`). This is that test.

A signal is data, not code: a small JSON object naming up to three fields from `FIELDS`. That is
what lets a model propose one without anything it writes being executed.

    {"combine": "sum", "terms": [{"field": "idio_return", "window": 21, "sign": -1}]}

Timing. Weights that earn the return of session `t` read bars strictly before `t - 1`, so there is
one full session between the last price read and the position. Membership, scores and risk
exposures all obey this. The long and short legs are a way to measure a signal; the account
cannot hold them.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from statistics import NormalDist
from typing import Any

import numpy as np

TOP_N = 500
EVERY = 5          # sessions between resets of the weights
LOOKBACK = 252     # sessions of history a member must have, and that risk exposures read
FACTORS = 5
BLOCK = 21
DELAY = 1          # full sessions between the last bar read and the first return earned
EVENT_LIFE = 60    # sessions an event's score is held
FILING_LIFE = 150  # sessions a filing speaks for a company; the next one is due after about 63
WINDOWS = (5, 21, 63, 126, 252)
MAX_TERMS = 3
TOP_TENTH = 1.755  # mean normal score of the top tenth, the unit planted edges are quoted in
COST = 0.001       # a dollar traded, for the cost line that is reported and not judged
#: A one-day move outside this is treated as the bound: one bad print must not decide a verdict.
CLIP = (-0.9, 1.0)

Array = Any  # numpy arrays; the package does not depend on numpy's typing plugin


@dataclass(frozen=True)
class Holders:
    """Which company held a ticker on a day, by the name its prices are stored under. A ticker nobody is known to have held is its own name."""

    held: Mapping[str, Sequence[tuple[str, str, str, str]]] = field(default_factory=dict)  # ticker -> (month, name, first bar, last bar)

    @classmethod
    def read(cls, manifest: Mapping[str, Any]) -> Holders:
        out: dict[str, list[tuple[str, str, str, str]]] = {}
        for month, names in manifest.get("held", {}).items():
            for ticker, name in names.items():
                if name in manifest["symbols"]:
                    out.setdefault(ticker, []).append((month, name, manifest["symbols"][name]["first"], manifest["symbols"][name]["last"]))
        return cls(out)

    def __call__(self, ticker: str, day: str) -> str:
        """The holder in the nearest month whose shares traded that day; if none did, in the nearest month."""
        known = self.held.get(ticker)
        if not known:
            return ticker
        far = lambda month: abs(int(month[:4]) * 12 + int(month[5:7]) - int(day[:4]) * 12 - int(day[5:7]))  # noqa: E731
        return min([k for k in known if k[2] <= day <= k[3]] or known, key=lambda k: far(k[0]))[1]


@dataclass
class Panel:
    """Dense daily arrays, sessions by symbols; NaN where a symbol has no bar."""

    calendar: list[date]
    symbols: list[str]
    open: Array
    high: Array
    low: Array
    close: Array
    volume: Array
    price_floor: Array  # the close the minimum-price rule reads; raw where the cache has it
    events: dict[str, list[int]] = field(default_factory=dict)  # symbol -> first session on or after each event
    #: symbol -> (first session on or after the filing day, its measures), oldest first
    filings: dict[str, list[tuple[int, dict[str, float]]]] = field(default_factory=dict)
    #: the same for earnings releases, kept apart: a release must not hide the report before it, nor a report the release
    releases: dict[str, list[tuple[int, dict[str, float]]]] = field(default_factory=dict)
    #: symbol -> (first session on or after the filing day, person, 1 bought or -1 sold), oldest first
    insiders: dict[str, list[tuple[int, int, int]]] = field(default_factory=dict)
    #: symbol -> (first session on or after the day it is known, what managers reported to hold), oldest first
    holdings: dict[str, list[tuple[int, dict[str, float]]]] = field(default_factory=dict)
    #: the same for what `tools/fetch_public.py` writes, each source by itself
    news: dict[str, list[tuple[int, dict[str, float]]]] = field(default_factory=dict)
    lobbying: dict[str, list[tuple[int, dict[str, float]]]] = field(default_factory=dict)
    deliveries: dict[str, list[tuple[int, dict[str, float]]]] = field(default_factory=dict)
    lateness: dict[str, list[tuple[int, dict[str, float]]]] = field(default_factory=dict)
    #: symbol -> (first session on or after the day it is known, the symbols it is named with in the news and how much), oldest first
    peers: dict[str, list[tuple[int, dict[str, float]]]] = field(default_factory=dict)
    ranks: tuple[int, int] = (0, TOP_N)  # which companies are members, by dollar volume
    holder: Holders = field(default_factory=Holders)  # what is filed is under the ticker of its day; the arrays are under the last one
    returns: Array = None
    overnight: Array = None
    market: Array = None
    _members: dict[int, Array] = field(default_factory=dict)

    def __post_init__(self) -> None:
        t, n = self.close.shape
        filled = _ffill(self.close)
        with np.errstate(invalid="ignore", divide="ignore"):
            r = self.close[1:] / filled[:-1] - 1.0
            gap = self.open[1:] / filled[:-1] - 1.0
        self.returns = np.zeros((t, n))
        self.returns[1:] = np.clip(np.nan_to_num(r, nan=0.0, posinf=0.0, neginf=0.0), *CLIP)
        self.overnight = np.zeros((t, n))
        self.overnight[1:] = np.clip(np.nan_to_num(gap, nan=0.0, posinf=0.0, neginf=0.0), *CLIP)
        self.filled = filled
        self.dollar = np.nan_to_num(self.close * self.volume)
        self.has = ~np.isnan(self.close)
        self.count = np.cumsum(self.has, axis=0)
        self.market = np.zeros(t)
        for i in range(LOOKBACK // 2 + 1, t):
            m = self.members(i - i % EVERY)
            if len(m):
                self.market[i] = self.returns[i, m].mean()

    def members(self, u: int) -> Array:
        """Column indexes of the members known at `u`, by the rule of `research.universe.members_at`:
        median dollar volume over 63 sessions, 126 bars of history, a last price of $5, still trading."""
        if u in self._members:
            return self._members[u]
        if u < 126:
            out = np.array([], dtype=int)
        else:
            live = self.has[max(0, u - 5):u].any(axis=0) & (self.count[u - 1] >= 126)
            live &= np.nan_to_num(last_known(self.price_floor[max(0, u - 5):u])) >= 5.0
            cols = np.flatnonzero(live)
            size = np.median(self.dollar[u - 63:u, :][:, cols], axis=0)
            order = np.lexsort((cols, -size))
            out = np.sort(cols[order[self.ranks[0]:self.ranks[1]]])
        self._members[u] = out
        return out


def _ffill(a: Array) -> Array:
    idx = np.where(~np.isnan(a), np.arange(len(a))[:, None], 0)
    np.maximum.accumulate(idx, axis=0, out=idx)
    return a[idx, np.arange(a.shape[1])]


def last_known(a: Array) -> Array:
    return _ffill(a)[-1]


# --- fields: each returns one value per column of `cols`, reading rows strictly before `u` --------


def _window(p: Panel, u: int, w: int, cols: Array, a: Array) -> Array:
    return a[u - w:u][:, cols]


def _idio(p: Panel, u: int, w: int, cols: Array) -> Array:
    return _window(p, u, w, cols, p.returns) - p.market[u - w:u, None]


def _vol(p: Panel, u: int, cols: Array, w: int = 63) -> Array:
    return np.maximum(_idio(p, u, w, cols).std(axis=0), 1e-4)


def _event(p: Panel, u: int, w: int, cols: Array) -> Array:
    """Market-adjusted return of the event session and the next, over trailing volatility. NaN when
    there was no event in the last `EVENT_LIFE` sessions whose second session is already known."""
    out = np.full(len(cols), np.nan)
    vol = _vol(p, u, cols)
    for i, c in enumerate(cols):
        known = [e for e in p.events.get(p.symbols[c], ()) if u - EVENT_LIFE <= e <= u - 2]
        if known:
            e = known[-1]
            out[i] = (p.returns[e:e + 2, c] - p.market[e:e + 2]).sum() / vol[i]
    return out


def _filing(name: str, of: str = "filings") -> Callable[[Panel, int, int, Array], Array]:
    def read(p: Panel, u: int, w: int, cols: Array) -> Array:
        """The last filing dated before session `u`; NaN without one in `FILING_LIFE` sessions. `w` is not used."""
        out = np.full(len(cols), np.nan)
        for i, c in enumerate(cols):
            known = [m for at, m in getattr(p, of).get(p.symbols[c], ()) if u - FILING_LIFE <= at < u]
            if known:
                out[i] = known[-1].get(name, np.nan)
        return out
    return read


def market_value(p: Panel, u: int, cols: Array) -> Array:
    """The shares of the last report at the price of a share now. The price moves on by the return since the filing, so that a split in between does not count."""
    out = np.full(len(cols), np.nan)
    now = last_known(p.close[u - 5:u][:, cols])
    for i, c in enumerate(cols):
        row = next((r for r in reversed(p.filings.get(p.symbols[c], ())) if u - FILING_LIFE <= r[0] < u), None)
        if row and np.isfinite(shares := row[1].get("shares", np.nan)):
            days = slice(max(row[0] - 5, 0), row[0] + 1)
            out[i] = shares * (last_known((p.price_floor[days] / p.close[days])[:, [c]])[0] * now[i])
    return out


def _less_size(x: Array, size: Array) -> Array:
    """What of `x` is left after a straight line on the log of `size`."""
    ok = np.isfinite(x) & (size > 0)
    out = np.full(len(x), np.nan)
    if ok.sum() > 2:
        s = np.log(size[ok])
        s -= s.mean()
        y = x[ok] - x[ok].mean()
        out[ok] = y - s * (s @ y) / max(float(s @ s), 1e-12)
    return out


def _dollars(p: Panel, u: int, cols: Array) -> Array:
    """Median dollars traded a day over 63 sessions, the size members are chosen by."""
    return np.median(p.dollar[u - 63:u][:, cols], axis=0)


def _of_peers(value: Callable[[Panel, int, Array], Array]) -> Callable[[Panel, int, int, Array], Array]:
    """The mean of a value over the companies a company is named with in the news, each by how much. Those without the value are left out."""
    def read(p: Panel, u: int, w: int, cols: Array) -> Array:
        near = [next((m for at, m in reversed(p.peers.get(p.symbols[c], ())) if u - FILING_LIFE <= at < u), {}) for c in cols]
        place = {s: i for i, s in enumerate(p.symbols)}
        others = np.array(sorted({place[s] for m in near for s in m if s in place}), dtype=int)
        known = dict(zip(others.tolist(), value(p, u, others).tolist(), strict=True)) if len(others) else {}
        out = np.full(len(cols), np.nan)
        for i, m in enumerate(near):
            got = [(x, known[place[s]]) for s, x in m.items() if s in place and np.isfinite(known[place[s]])]
            if got:
                out[i] = sum(x * v for x, v in got) / sum(x for x, _ in got)
        return out
    return read


def _last_month(p: Panel, u: int, cols: Array) -> Array:
    """Market-adjusted return of 21 sessions; NaN for a share that did not trade in them all."""
    idio = _idio(p, u, 21, cols)
    return np.where(p.has[u - 21:u][:, cols].all(axis=0), idio.sum(axis=0), np.nan)


def _insiders(p: Panel, u: int, w: int, cols: Array) -> Array:
    """Of the directors and officers whose trades were filed in the `w` sessions before `u`, the share who
    bought less the share who sold. NaN when nobody did either."""
    out = np.full(len(cols), np.nan)
    for i, c in enumerate(cols):
        known = [(person, side) for at, person, side in p.insiders.get(p.symbols[c], ()) if u - w <= at < u]
        bought, sold = {x for x, side in known if side > 0}, {x for x, side in known if side < 0}
        if known:
            out[i] = (len(bought) - len(sold)) / len(bought | sold)
    return out


def _shock(p: Panel, u: int, w: int, cols: Array) -> Array:
    """As `_event`, with the event read off the tape: the latest session whose volume was at least
    three times the median of the 63 sessions before it. Needs no outside data."""
    v = np.nan_to_num(p.volume[u - EVENT_LIFE - 63:u][:, cols])
    base = np.median(np.lib.stride_tricks.sliding_window_view(v, 63, axis=0)[:EVENT_LIFE - 1], axis=2)
    hit = v[63:63 + EVENT_LIFE - 1] >= 3.0 * np.maximum(base, 1.0)  # leaves room for the next session
    row = np.where(hit.any(axis=0), EVENT_LIFE - 2 - hit[::-1].argmax(axis=0), -1)
    idio = _idio(p, u, EVENT_LIFE, cols)
    j = np.arange(len(cols))
    move = idio[row, j] + idio[np.minimum(row + 1, EVENT_LIFE - 1), j]
    return np.where(row >= 0, move / _vol(p, u, cols), np.nan)


FIELDS: dict[str, tuple[Callable[[Panel, int, int, Array], Array], str]] = {
    "return": (lambda p, u, w, c: _window(p, u, w, c, p.returns).sum(axis=0), "total return over the window"),
    "idio_return": (lambda p, u, w, c: _idio(p, u, w, c).sum(axis=0) / _vol(p, u, c),
                    "return minus the market's, over volatility"),
    "overnight_return": (lambda p, u, w, c: _window(p, u, w, c, p.overnight).sum(axis=0),
                         "sum of close-to-open returns"),
    "intraday_return": (lambda p, u, w, c: (_window(p, u, w, c, p.returns) - _window(p, u, w, c, p.overnight)).sum(axis=0),
                        "sum of open-to-close returns"),
    "volatility": (lambda p, u, w, c: _idio(p, u, w, c).std(axis=0), "volatility of the market-adjusted return"),
    "max_return": (lambda p, u, w, c: _window(p, u, w, c, p.returns).max(axis=0), "largest one-day return"),
    "skewness": (lambda p, u, w, c: skew(_idio(p, u, w, c)), "skewness of the market-adjusted return"),
    "near_high": (lambda p, u, w, c: p.filled[u - 1, c] / np.nanmax(p.filled[u - w:u][:, c], axis=0),
                  "last price over the highest close of the window"),
    "volume_trend": (lambda p, u, w, c: np.log1p(_window(p, u, w, c, p.dollar).mean(axis=0))
                     - np.log1p(_window(p, u, 252, c, p.dollar).mean(axis=0)), "dollar volume against its yearly average"),
    "illiquidity": (lambda p, u, w, c: np.log((np.abs(_window(p, u, w, c, p.returns))
                                               / np.maximum(_window(p, u, w, c, p.dollar), 1.0)).mean(axis=0) + 1e-15),
                    "price move per dollar traded"),
    "price_volume_corr": (lambda p, u, w, c: corr(_idio(p, u, w, c), np.log1p(_window(p, u, w, c, p.dollar))),
                          "correlation of return with dollar volume"),
    "volume_shock_return": (_shock, "return around the last day of three times normal volume, 60 days"),
    "earnings_return": (_event, "return around the last earnings date, 60 days"),
    "cash_profit": (_filing("cash_profit"), "a year of operating cash flow over assets, last filing"),
    "accruals": (_filing("accruals"), "a year of net income less operating cash flow, over assets, last filing"),
    "profit_change": (_filing("profit_change"), "net income of the year less that of the year before, over assets"),
    "text_same": (_filing("text_same"), "how alike the last filing's words are to the same form a year earlier"),
    "text_learned": (_filing("text_learned"), "what the change of words in the last filing was followed by in earlier filings"),
    "releases_learned": (_filing("releases_learned", "releases"), "the same for the words of the last earnings release"),
    "releases_read": (_filing("releases_read", "releases"), "what a language model found in the last earnings release, good news counted up"),
    "holders_change": (_filing("holders_change", "holdings"), "how many more managers hold it than a quarter before, as a part of all, from their 13F reports"),
    "news_tone": (_filing("news_tone", "news"), "tone of 13 weeks of news about it, good words less bad ones"),
    "news_count": (lambda p, u, w, c: _less_size(np.log1p(_filing("news_count", "news")(p, u, w, c) * 28), _dollars(p, u, c)),
                   "articles about it in four weeks, against companies that trade as much"),
    "peers_return": (_of_peers(_last_month), "last month's return of the companies it is named with in the news"),
    "peers_tone": (_of_peers(lambda p, u, c: _filing("news_tone", "news")(p, u, 252, c)), "tone of the news about the companies it is named with"),
    "failed_deliveries": (lambda p, u, w, c: _filing("failed_dollars", "deliveries")(p, u, w, c) / np.maximum(_dollars(p, u, c), 1.0),
                          "dollars of its shares that were not delivered in time, over dollars traded"),
    "lobbying": (lambda p, u, w, c: _filing("lobbying", "lobbying")(p, u, w, c) / market_value(p, u, c), "a year of spending on lobbying over market value"),
    "filed_later": (_filing("filed_later", "lateness"), "days later than a year before that the last report came"),
    "insider_net": (_insiders, "share of insiders who bought less the share who sold, by filing day"),
}
#: Fields where many members share a value. Equal values get the mean of their scores there, not an order by column.
#: The others keep the ranking that every recorded result was made with.
TIED = frozenset({"insider_net", "releases_read", "failed_deliveries", "lobbying", "filed_later"})


def skew(x: Array) -> Array:
    d = x - x.mean(axis=0)
    return (d ** 3).mean(axis=0) / np.maximum(d.std(axis=0), 1e-6) ** 3


def corr(x: Array, y: Array) -> Array:
    dx, dy = x - x.mean(axis=0), y - y.mean(axis=0)
    return (dx * dy).mean(axis=0) / np.maximum(dx.std(axis=0) * dy.std(axis=0), 1e-12)


def parse_signal(text: str | Mapping[str, Any]) -> dict[str, Any]:
    """The signal in canonical form, or ValueError. Nothing outside the whitelist gets through."""
    raw = json.loads(text) if isinstance(text, str) else dict(text)
    if not isinstance(raw, dict) or set(raw) - {"combine", "terms"}:
        raise ValueError("a signal has only `combine` and `terms`")
    combine, terms = raw.get("combine", "sum"), raw.get("terms")
    if combine not in ("sum", "product") or not isinstance(terms, list) or not 1 <= len(terms) <= MAX_TERMS:
        raise ValueError(f"combine is sum or product, over 1 to {MAX_TERMS} terms")
    if combine == "product" and len(terms) != 2:
        raise ValueError("a product takes two terms")
    out = []
    for term in terms:
        if not isinstance(term, dict) or set(term) != {"field", "window", "sign"}:
            raise ValueError("a term has `field`, `window` and `sign`")
        if term["field"] not in FIELDS or term["window"] not in WINDOWS or term["sign"] not in (1, -1):
            raise ValueError(f"unknown term {term!r}")
        out.append({"field": term["field"], "sign": int(term["sign"]), "window": int(term["window"])})
    if len({(t["field"], t["window"]) for t in out}) != len(out):
        raise ValueError("a term is repeated")
    return {"combine": combine, "terms": sorted(out, key=lambda t: (t["field"], t["window"]))}


def normal_scores(x: Array) -> Array:
    """Ranks mapped to a standard normal. A missing value scores 0, which is no view."""
    z = np.zeros(len(x))
    ok = np.flatnonzero(np.isfinite(x))
    if len(ok) >= 2:
        order = np.argsort(np.argsort(x[ok], kind="stable"), kind="stable")
        z[ok] = _quantiles(len(ok))[order]
    return z


def level_ties(x: Array, z: Array) -> Array:
    """`z` with members of equal `x` given their mean."""
    out = z.copy()
    ok = np.flatnonzero(np.isfinite(x))
    if len(ok) >= 2:
        _, group, size = np.unique(x[ok], return_inverse=True, return_counts=True)
        out[ok] = (np.bincount(group, weights=z[ok]) / size)[group]
    return out


_Q: dict[int, Array] = {}


def _quantiles(n: int) -> Array:
    if n not in _Q:
        inv = NormalDist().inv_cdf
        _Q[n] = np.array([inv((i + 0.5) / n) for i in range(n)])
    return _Q[n]


def score(panel: Panel, signal: Mapping[str, Any], u: int, cols: Array) -> Array:
    parts = []
    for t in signal["terms"]:
        x = FIELDS[t["field"]][0](panel, u, t["window"], cols)
        z = normal_scores(x)
        parts.append(t["sign"] * (level_ties(x, z) if t["field"] in TIED else z))
    return parts[0] * parts[1] if signal["combine"] == "product" else np.sum(parts, axis=0)


def exposures(panel: Panel, u: int, cols: Array, factors: int = FACTORS) -> Array:
    """An orthonormal basis of the common risk to remove: a constant, beta, and `factors` principal
    components of what beta leaves, all from the `LOOKBACK` sessions before `u`."""
    y = panel.returns[u - LOOKBACK:u][:, cols]
    m = panel.market[u - LOOKBACK:u]
    mc, yc = m - m.mean(), y - y.mean(axis=0)
    beta = (yc * mc[:, None]).mean(axis=0) / max(float(m.var()), 1e-12)
    rest = yc - np.outer(mc, beta)
    _, _, vt = np.linalg.svd(rest / np.maximum(rest.std(axis=0), 1e-6), full_matrices=False)
    basis: Array = np.linalg.qr(np.column_stack([np.ones(len(cols)), beta, vt[:factors].T]))[0]
    return basis


def neutral_weights(z: Array, basis: Array) -> Array:
    """`z` with the common risk projected out, scaled to one dollar of gross exposure."""
    w = z - basis @ (basis.T @ z)
    gross = np.abs(w).sum()
    return w / gross if gross > 1e-9 else np.zeros(len(z))


def eligible(panel: Panel, u: int) -> Array:
    m = panel.members(u)
    return m[panel.count[u - 1, m] >= LOOKBACK]


Scorer = Callable[[Panel, int, Array], Array]


def run(panel: Panel, scorer: Scorer, start: int, end: int, *,
        bases: dict[int, tuple[Array, Array]] | None = None) -> dict[str, Any]:
    """Daily market-adjusted return of the neutral weights over sessions [start, end).

    `gain` is each day's exposure to the score itself: what a planted return of one per unit of
    score would have added. Only `calibrate` uses it. `bases` caches members and exposures.
    """
    if start < LOOKBACK + DELAY:
        raise ValueError(f"the first session needs {LOOKBACK + DELAY} sessions of history, it has {start}")
    daily, gain, turnover, covered = np.zeros(end - start), np.zeros(end - start), [], []
    previous = np.zeros(len(panel.symbols))
    for t in range(start, end, EVERY):
        u = t - DELAY
        if bases is not None and u in bases:
            cols, basis = bases[u]
        else:
            cols = eligible(panel, u)
            basis = exposures(panel, u, cols)
            if bases is not None:
                bases[u] = (cols, basis)
        z = scorer(panel, u, cols)
        w = neutral_weights(z, basis)
        stop = min(end, t + EVERY)
        daily[t - start:stop - start] = panel.returns[t:stop][:, cols] @ w
        gain[t - start:stop - start] = float(w @ z)
        full = np.zeros(len(panel.symbols))
        full[cols] = w
        turnover.append(float(np.abs(full - previous).sum()))
        covered.append(float((z != 0).mean()))
        previous = full
    market = panel.market[start:end]
    centred = market - market.mean()
    beta = float((daily * centred).mean() / max(float(market.var()), 1e-12))
    return {"daily": daily - beta * centred, "gain": gain, "traded_per_year": float(np.sum(turnover)) * 252 / (end - start),
            "scored_share": float(np.mean(covered)), "beta": beta}


def judge(daily: Array) -> dict[str, float]:
    """One-sided test that the mean is above zero, with the standard error of 21-session blocks."""
    n = len(daily) // BLOCK
    if n < 12:
        raise ValueError(f"{n} blocks of {BLOCK} sessions cannot support a verdict")
    blocks = daily[:n * BLOCK].reshape(n, BLOCK).mean(axis=1)
    se = float(blocks.std(ddof=1)) / n ** 0.5
    t = float(blocks.mean()) / se if se > 0 else 0.0
    return {"annual_pct": float(blocks.mean()) * 25200, "se_pct": se * 25200, "t": t,
            "p_one_sided": _student_sf(t, n - 1), "blocks": n,
            "ir": float(daily.mean() / max(float(daily.std()), 1e-12)) * 252 ** 0.5}


def _student_sf(t: float, df: int) -> float:
    """P(T > t), by integrating the density: the package does not depend on scipy."""
    from math import exp, lgamma, pi, sqrt

    c = exp(lgamma((df + 1) / 2) - lgamma(df / 2)) / sqrt(df * pi)
    x = np.linspace(0.0, abs(t), 4001)
    y = c * (1 + x * x / df) ** (-(df + 1) / 2)
    area = float(((y[1:] + y[:-1]) / 2 * np.diff(x)).sum())
    tail = max(0.0, 0.5 - area)
    return tail if t >= 0 else 1.0 - tail


def evaluate(panel: Panel, signal: Mapping[str, Any], start: int, end: int,
             bases: dict[int, tuple[Array, Array]] | None = None) -> dict[str, Any]:
    r = run(panel, lambda p, u, c: score(p, signal, u, c), start, end, bases=bases)
    out = {**judge(r["daily"]), "traded_per_year": r["traded_per_year"], "scored_share": r["scored_share"]}
    out["net_annual_pct"] = out["annual_pct"] - r["traded_per_year"] * COST * 100
    half = len(r["daily"]) // 2
    out["first_half_pct"], out["second_half_pct"] = (float(x.mean()) * 25200 for x in (r["daily"][:half], r["daily"][half:]))
    return out


def calibrate(panel: Panel, start: int, end: int, *, edges: Sequence[float], paths: int, seed: int,
              level: float = 0.05) -> dict[str, float]:
    """Share of paths judged positive when a random, persistent score carries `edge` per cent a year
    for the top tenth. REAL returns, SYNTHETIC effect. Edge 0 is the false-pass rate."""
    rng = np.random.default_rng(seed)
    hits = dict.fromkeys(edges, 0)
    bases: dict[int, tuple[Array, Array]] = {}
    keep = 0.9 ** (EVERY / 21)
    for _ in range(paths):
        state = {"x": rng.standard_normal(len(panel.symbols)), "u": -1}

        def scorer(p: Panel, u: int, cols: Array, state: dict[str, Any] = state) -> Array:
            state["x"] = keep * state["x"] + (1 - keep * keep) ** 0.5 * rng.standard_normal(len(p.symbols))
            return normal_scores(state["x"][cols])

        # The planted part is linear in the edge, so one pass serves every edge.
        base = run(panel, scorer, start, end, bases=bases)
        for e in edges:
            hits[e] += judge(base["daily"] + e / 100 / TOP_TENTH * base["gain"] / 252)["p_one_sided"] < level
    return {str(e): hits[e] / paths for e in edges}


# --- loading ------------------------------------------------------------------------------------


def _read(task: tuple[str, str]) -> tuple[str, list[tuple[str, float, float, float, float, float]]]:
    path, before = task
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = [(b["t"][:10], b["o"], b["h"], b["l"], b["c"], b["v"]) for b in data.get("bars") or [] if b["t"][:10] < before]
    return Path(path).stem, rows


def _table(cache: Path, before: date, workers: int) -> dict[str, list[tuple[str, float, float, float, float, float]]]:
    names = json.loads((cache / "manifest.json").read_text(encoding="utf-8"))["symbols"]
    tasks = [(str(cache / f"{s}.json"), before.isoformat()) for s in sorted(names)]
    with ProcessPoolExecutor(workers) as pool:
        return {s: rows for s, rows in pool.map(_read, tasks, chunksize=64) if rows}


def load_panel(cache: Path, before: date, *, raw_cache: Path | None = None, workers: int = 16,
               ranks: tuple[int, int] = (0, TOP_N)) -> Panel:
    """Bars before `before`. With `raw_cache`, the minimum-price rule reads unadjusted closes, so a
    split that came later cannot decide who was a member."""
    table = _table(cache, before, workers)
    symbols = sorted(table)
    # A real session has bars for many names; a stray date from one bad file is not a session.
    seen: dict[str, int] = {}
    for rows in table.values():
        for row in rows:
            seen[row[0]] = seen.get(row[0], 0) + 1
    calendar = sorted(d for d, k in seen.items() if k >= max(1, len(symbols) // 20))
    index = {d: i for i, d in enumerate(calendar)}
    a = np.full((5, len(calendar), len(symbols)), np.nan)
    for j, s in enumerate(symbols):
        for row in table[s]:
            i = index.get(row[0])
            if i is not None:
                a[:, i, j] = row[1:]
    floor = a[3]
    if raw_cache is not None:
        raw, column = _table(raw_cache, before, workers), {s: j for j, s in enumerate(symbols)}
        floor = np.full(a[3].shape, np.nan)
        for s, rows in raw.items():
            if s in column:
                for row in rows:
                    i = index.get(row[0])
                    if i is not None:
                        floor[i, column[s]] = row[4]
    holder = Holders.read(json.loads((cache / "manifest.json").read_text(encoding="utf-8")))
    return Panel([date.fromisoformat(d) for d in calendar], symbols, a[0], a[1], a[2], a[3], a[4], price_floor=floor, ranks=ranks, holder=holder)


def _by_company(panel: Panel, filed: Mapping[str, Sequence[Any]]) -> dict[str, list[Any]]:
    out: dict[str, list[Any]] = {}
    for ticker, rows in filed.items():
        for row in rows:
            out.setdefault(panel.holder(ticker, (row if isinstance(row, str) else row[0])[:10]), []).append(row)
    return out


def attach_events(panel: Panel, dates: Mapping[str, Sequence[str]]) -> None:
    """Map each event date to the first session on or after it."""
    cal = np.array([d.toordinal() for d in panel.calendar])
    for symbol, days in _by_company(panel, dates).items():
        at = sorted({int(np.searchsorted(cal, date.fromisoformat(d[:10]).toordinal())) for d in days})
        panel.events[symbol] = [i for i in at if 0 < i < len(cal)]


def attach_filings(panel: Panel, filed: Mapping[str, Sequence[tuple[str, dict[str, float]]]], to: str = "filings") -> None:
    """Map each filing to the first session on or after the day it was filed. `to` names the table of the panel it goes into."""
    cal = np.array([d.toordinal() for d in panel.calendar])
    for symbol, rows in _by_company(panel, filed).items():
        at = [(int(np.searchsorted(cal, date.fromisoformat(day).toordinal())), dict(m)) for day, m in rows]
        getattr(panel, to)[symbol] = [(i, m) for i, m in sorted(at, key=lambda x: x[0]) if 0 < i < len(cal)]


def attach_public(panel: Panel, told: Mapping[str, Mapping[str, Sequence[tuple[str, dict[str, float]]]]], until: str) -> None:
    """What `tools/fetch_public.py` wrote: source -> ticker -> (day it is known, measures). Nothing known after the day `until` is taken."""
    for source, rows in told.items():
        kept = {t: [(day, m) for day, m in r if day <= until] for t, r in rows.items()}
        if source == "peers":  # the others are under tickers too
            kept = {t: [(day, {panel.holder(o, day): x for o, x in m.items()}) for day, m in r] for t, r in kept.items()}
        attach_filings(panel, kept, source)


def attach_insiders(panel: Panel, filed: Mapping[str, Sequence[tuple[str, int, int]]]) -> None:
    """Map each insider's report to the first session on or after the day it was filed."""
    cal = np.array([d.toordinal() for d in panel.calendar])
    for symbol, rows in _by_company(panel, filed).items():
        at = sorted((int(np.searchsorted(cal, date.fromisoformat(day).toordinal())), int(person), int(side)) for day, person, side in rows)
        panel.insiders[symbol] = [r for r in at if 0 < r[0] < len(cal)]
