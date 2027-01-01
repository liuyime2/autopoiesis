"""A portfolio that finds its own signals: every basic signal is on the table, and once a month the past decides which are held. Research only.

Nobody proposes and nobody picks. A basic signal is one field of `breadth.FIELDS` over one window. Each is run as a one-dollar
portfolio with common risk removed. Once a month the weights are set again from the returns of all of them, so a signal comes in
when its record has earned it, changes sign when it was the wrong way round, and leaves when the record fades.

There are many signals and most resemble others, so the credit for a good year cannot be split by looking at each alone. The
weights are those of Kozak, Nagel and Santosh, "Shrinking the cross-section" (2020): the best mix under the belief that a high
return for little risk is luck, which shrinks most what carries least common movement. A signal is held only while
it is expected to earn more than it pays to trade. A published sign counts as some years of 1% a year; no other signal gets a head start.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import numpy as np

from autopoiesis.research import alpha_loop, breadth

Array = Any
#: The same number at every window.
TEXTS = ("text_learned", "releases_learned", "releases_read")
PUBLIC = ("news_tone", "news_count", "peers_return", "peers_tone", "failed_deliveries", "lobbying", "filed_later")   # of tools/fetch_public.py
EXTRA = (*TEXTS, "holders_change", *PUBLIC)   # on the table only when asked for
FLAT = ("cash_profit", "accruals", "profit_change", "text_same", "volume_shock_return", *EXTRA)
#: Left out: a dates file that lists only survivors, scores of texts, which are themselves learned or read, and what came later. `also` puts them in.
LEFT_OUT = ("earnings_return", *EXTRA)
PACE = 0.15          # the part of the way to its new weights a signal goes each week
BEST_RATIO = 2.0     # the yearly return over risk that the best mix is believed to have, about: sets the shrinkage
ENOUGH = 60          # sessions without which nothing is held


def every_signal(published: Sequence[dict[str, Any]], also: Sequence[str] = ()) -> tuple[list[dict[str, Any]], Array]:
    """All basic signals, and for each the sign it was published with, or 0."""
    signs = {(s["terms"][0]["field"], s["terms"][0]["window"]): s["terms"][0]["sign"] for s in published}
    named = dict(signs.keys())
    keys = [(f, w) for f in sorted(set(breadth.FIELDS) - set(LEFT_OUT) | set(also)) for w in ([named.get(f, breadth.WINDOWS[-1])] if f in FLAT else breadth.WINDOWS)]
    if missing := set(signs) - set(keys):
        raise ValueError(f"published signals that are not basic ones: {sorted(missing)}")
    return ([breadth.parse_signal({"terms": [{"field": f, "window": w, "sign": 1}]}) for f, w in keys],
            np.array([float(signs.get(k, 0)) for k in keys]))


def signed_mix(mean: Array, cov: Array, cost: Array) -> Array:
    """The weights of either sign that maximise `mean . a - cost . |a| - a . cov . a / 2`."""
    a: Array = np.zeros(len(mean))
    pull: Array = np.zeros(len(mean))
    for _ in range(500):
        moved = 0.0
        for k in range(len(a)):
            left = mean[k] - pull[k] + cov[k, k] * a[k]
            new = np.sign(left) * max(0.0, abs(left) - cost[k]) / cov[k, k]
            if new != a[k]:
                pull += cov[:, k] * (new - a[k])
                moved = max(moved, abs(new - a[k]))
                a[k] = new
        if moved <= 1e-7 * max(1e-12, float(np.abs(a).max())):
            break
    return a


def held_down(a: Array, most: float) -> Array:
    """`a` with no signal above the share `most` of the whole."""
    for _ in range(100):
        limit = most * np.abs(a).sum()
        if np.abs(a).max() <= limit * (1 + 1e-6) or np.count_nonzero(a) * most <= 1:
            break
        a = np.clip(a, -limit, limit)
    return a


def believer(signs: Array, most: float = 1.0, even: bool = False) -> Callable[[Array, Array, alpha_loop.Learner], Array]:
    """For `alpha_loop.combine`: weights on all signals from their past daily returns and the dollars each trades a day.

    The belief shrinks a signal by its variance, so the quiet ones most, though quiet is not the same as false. With `even` all are first
    brought to the same risk.
    """
    def believe(past: Array, traded_per_day: Array, how: alpha_loop.Learner) -> Array:
        out = np.zeros(past.shape[1])
        live = past.std(axis=0) > 1e-9
        if len(past) < ENOUGH or not live.any():
            return out
        x, n = past[:, live], len(past)
        cov: Array = np.cov(x, rowvar=False).reshape(x.shape[1], x.shape[1])
        head_start = np.where(signs[live] != 0, np.diag(cov) / (how.prior_sd_pct / 25200) ** 2, 0.0)  # in sessions
        mean = (head_start * signs[live] * how.prior_pct / 25200 + x.sum(axis=0)) / (head_start + n)
        size = np.sqrt(np.diag(cov)) if even else np.ones(len(cov))
        cov = cov / np.outer(size, size)
        cov = cov + np.eye(len(cov)) * np.trace(cov) / (BEST_RATIO ** 2 / 252 * n)
        out[live] = held_down(signed_mix(mean / size, cov, how.cost * traded_per_day[live] / size) / size, most)
        return out
    return believe


def by_chance(believe: Callable[..., Array], rng: Any, count: int) -> Callable[..., Array]:
    """The control: the same weights, handed to signals drawn by chance, either way round."""
    other, sign = rng.permutation(count), rng.choice((-1.0, 1.0), count)
    return lambda past, traded, how: believe(past, traded, how)[other] * sign
