"""Learn from past filings which words, when used more than a year before, came before better or worse returns. Research only.

No list of good and bad words and no language model: the weights come from what happened after earlier filings, so a test
over many years is not spoilt by a model that has read about them.

A filing is the change, word by word, of the square root of the word's share against the same form a year earlier. Its outcome is
the company's return over the twelve weekly resets after it can be used, with the common risk of `breadth.exposures` removed, over
its volatility. On the first day of each quarter a ridge regression is fitted to every filing whose outcome was complete before
that day, and scores the filings of the quarter. A filing keeps the score it was given.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np

from autopoiesis.research import breadth

Array = Any
WEEKS = 12           # resets the outcome is summed over: a filing is news until the next one
IN_FILINGS = 0.2     # share of the filings before `FIRST_FIT` a word must be in
EXPLAINS = 0.01      # share of the outcome's variance the words together are believed to explain; sets the ridge
FIRST_FIT = date(2018, 1, 1)
FEWEST = 500         # outcomes without which nothing is fitted


@dataclass
class Filings:
    tickers: list[str]
    filed: list[date]    # ascending
    x: Array             # filings by words


def vocabulary(counts: Sequence[Mapping[str, int]]) -> list[str]:
    seen: dict[str, int] = {}
    for c in counts:
        for w in c:
            seen[w] = seen.get(w, 0) + 1
    return sorted(w for w, n in seen.items() if n >= IN_FILINGS * len(counts))


def change(now: Mapping[str, int], before: Mapping[str, int], column: Mapping[str, int]) -> Array:
    out = np.zeros(len(column), np.float32)
    for counts, sign in ((now, 1.0), (before, -1.0)):
        total = sum(counts.values())
        for w, n in counts.items():
            if w in column:
                out[column[w]] += sign * (n / total) ** 0.5
    return out


@dataclass
class Outcomes:
    row: Array           # index into `Filings`
    y: Array
    known: list[date]    # the last session that is in the outcome


def outcomes(panel: breadth.Panel, filings: Filings, start: int, end: int, bases: dict[int, tuple[Array, Array]]) -> Outcomes:
    """What followed each filing of a member. The first reset that may use a filing is the first whose last read bar is on or after it."""
    resets = list(range(start, end - breadth.EVERY + 1, breadth.EVERY))
    left = np.full((len(resets), len(panel.symbols)), np.nan)
    for i, t in enumerate(resets):
        u = t - breadth.DELAY
        if u not in bases:
            cols = breadth.eligible(panel, u)
            bases[u] = cols, breadth.exposures(panel, u, cols)
        cols, basis = bases[u]
        r = panel.returns[t:t + breadth.EVERY][:, cols].sum(axis=0)
        left[i, cols] = (r - basis @ (basis.T @ r)) / (panel.returns[u - 63:u][:, cols].std(axis=0) + 1e-4) / (WEEKS * breadth.EVERY) ** 0.5
    column = {s: i for i, s in enumerate(panel.symbols)}
    calendar = np.array([d.toordinal() for d in panel.calendar])
    reads = np.array(resets) - breadth.DELAY
    row, y, known = [], [], []
    for k, (ticker, day) in enumerate(zip(filings.tickers, filings.filed, strict=True)):
        at = int(np.searchsorted(calendar, day.toordinal()))
        i = int(np.searchsorted(reads, at, side="right"))  # `breadth._filing` asks for at < u
        ticker = panel.holder(ticker, day.isoformat())
        if ticker not in column or i + WEEKS > len(resets) or (i == 0 and at < reads[0] - breadth.EVERY):
            continue
        after = left[i:i + WEEKS, column[ticker]]
        if np.isfinite(after).all():
            row.append(k)
            y.append(float(np.clip(after.sum(), -5, 5)))
            known.append(panel.calendar[resets[i + WEEKS - 1] + breadth.EVERY - 1])
    return Outcomes(np.array(row, dtype=int), np.array(y), known)


def fit(x: Array, y: Array) -> tuple[Array, Array, Array]:
    """Weights of a ridge regression whose words are believed, all together, to explain `EXPLAINS` of the outcome."""
    middle, spread = x.mean(axis=0), x.std(axis=0)
    spread = np.where(spread > 1e-9, spread, np.inf)
    z = (x - middle) / spread
    gram = z.T @ z
    gram[np.diag_indices_from(gram)] += x.shape[1] * (1 - EXPLAINS) / EXPLAINS
    return np.linalg.solve(gram, z.T @ ((y - y.mean()) / max(float(y.std()), 1e-9))), middle, spread


def quarters(last: date) -> list[date]:
    out = [FIRST_FIT]
    while out[-1] <= last:
        y, m = out[-1].year, out[-1].month + 3
        out.append(date(y + (m > 12), (m - 1) % 12 + 1, 1))
    return out


def walk(filings: Filings, seen: Sequence[Outcomes]) -> tuple[Array, list[tuple[date, int, Array]]]:
    """A score for each filing from the model of its quarter; NaN where there was none. Filings before the first fit get the first."""
    row = np.concatenate([s.row for s in seen])
    y = np.concatenate([s.y for s in seen])
    known = np.array([d.toordinal() for s in seen for d in s.known])
    filed = np.array([d.toordinal() for d in filings.filed])
    score = np.full(len(filed), np.nan)
    models: list[tuple[date, int, Array]] = []
    days = quarters(filings.filed[-1])
    for i, day in enumerate(days[:-1]):
        use = known < day.toordinal()
        if use.sum() < FEWEST:
            continue
        beta, middle, spread = fit(filings.x[row[use]], y[use])
        which = (filed < days[i + 1].toordinal()) & (filed >= (0 if not models else day.toordinal()))
        score[which] = ((filings.x[which] - middle) / spread) @ beta
        models.append((day, int(use.sum()), beta))
    return score, models


def attach(panel: breadth.Panel, filings: Filings, score: Array, name: str = "text_learned", to: str = "filings") -> None:
    """Add the scores to the panel as a measure of each filing, or with `to="releases"` of each release, beside those it has."""
    rows: dict[str, list[tuple[str, dict[str, float]]]] = {}
    for ticker, day, s in zip(filings.tickers, filings.filed, score, strict=True):
        if np.isfinite(s):
            rows.setdefault(ticker, []).append((day.isoformat(), {name: float(s)}))
    kept, old = panel.filings, getattr(panel, to)
    panel.filings = {}  # not the caller's own table
    breadth.attach_filings(panel, rows)
    new, panel.filings = panel.filings, kept
    out = dict(old)
    for ticker, added in new.items():
        merged: dict[int, dict[str, float]] = {}
        for at, m in [*old.get(ticker, ()), *added]:
            merged.setdefault(at, {}).update(m)
        out[ticker] = sorted(merged.items())
    setattr(panel, to, out)
