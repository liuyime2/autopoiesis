"""The v5 cross-sectional candidates: three textbook scores over the point-in-time universe.

Research only. Registered in `docs/research/specs/v5-xsection-top500.spec` before any of their
returns were computed; the parameters are the conventional ones from the literature, not chosen
from this data. Each candidate holds half of the current members, equal weight, against all
members equal weight (the exposure-matched buy-and-hold of the x2 rule), and is judged with the
other two as one Holm family. A score at session `t` reads returns strictly before `t`; a name
with less of its own history than the score needs is not eligible, and stays in the benchmark.
"""
from __future__ import annotations

import multiprocessing
from collections.abc import Callable, Mapping, Sequence
from statistics import pstdev
from typing import Any

from autopoiesis.research.gate_calibration import COST, selection_series, v4_verdicts

EVERY = 4  # grid points of 5 sessions: rebalance every 20 sessions
SEED = 20261124  # bootstrap seed, registered


def _compound(r: Sequence[float]) -> float:
    out = 1.0
    for x in r:
        out *= 1.0 + x
    return out - 1.0


def _market_series(panel: Mapping[str, Any]) -> list[float]:
    """Causal per-session equal-weight market return using active membership strictly up to t."""
    returns, grid, members = panel["returns"], panel["grid"], panel["members"]
    n_sessions = len(panel["calendar"])
    mkt = [0.0] * n_sessions
    if not grid or not members:
        return mkt
    g = 0
    for t in range(n_sessions):
        while g + 1 < len(grid) and grid[g + 1] <= t:
            g += 1
        if t < grid[0] or not members[g]:
            continue
        active = members[g]
        mkt[t] = sum(returns[s][t] for s in active) / len(active)
    return mkt


def _idio_mom_12_1(r: Sequence[float], mkt: Sequence[float], t: int) -> float:
    """Cumulative [t-252, t-21) market-residual return scaled by 63d residual volatility."""
    excess = sum(r[u] - mkt[u] for u in range(t - 252, t - 21))
    vol = max(1e-6, pstdev(r[u] - mkt[u] for u in range(t - 63, t)))
    return excess / vol


def _idio_rev_1d(r: Sequence[float], mkt: Sequence[float], t: int) -> float:
    """Negated 1-day market-residual return scaled by 21d residual volatility."""
    excess = r[t - 1] - mkt[t - 1]
    vol = max(1e-6, pstdev(r[u] - mkt[u] for u in range(t - 21, t)))
    return -excess / vol


def _idio_rev_5d(r: Sequence[float], mkt: Sequence[float], t: int) -> float:
    """Negated 5-day market-residual return scaled by 21d residual volatility."""
    excess = sum(r[u] - mkt[u] for u in range(t - 5, t))
    vol = max(1e-6, pstdev(r[u] - mkt[u] for u in range(t - 21, t)))
    return -excess / vol


def _rank01(values: Mapping[str, float]) -> dict[str, float]:
    """Cross-sectional rank mapped monotonically to [0.0, 1.0] with deterministic symbol tie-break."""
    if not values:
        return {}
    ordered = sorted(values, key=lambda s: (values[s], s))
    denom = max(1, len(ordered) - 1)
    return {s: i / denom for i, s in enumerate(ordered)}


def apply_rank_buffer(
    ranked: Sequence[str],
    held: Sequence[str],
    k: int,
    buffer_mult: float = 1.0,
) -> list[str]:
    """Keep held symbols remaining inside top `k * buffer_mult`, then fill from `ranked`."""
    if k <= 0:
        return []
    if buffer_mult <= 1.0 or not held:
        return list(ranked[:k])
    buf_k = min(len(ranked), max(k, int(k * buffer_mult)))
    buf_set = set(ranked[:buf_k])
    kept = [s for s in held if s in buf_set]
    pick = list(kept)
    seen = set(pick)
    for sym in ranked:
        if len(pick) >= k:
            break
        if sym not in seen:
            pick.append(sym)
            seen.add(sym)
    return pick[:k]


#: name -> (sessions of own history needed, score of a name's returns before t, hold the highest?)
CANDIDATES: dict[str, tuple[int, Callable[[Sequence[float], int], float], bool]] = {
    "MOM_12_1": (252, lambda r, t: _compound(r[t - 252:t - 21]), True),
    "REV_1M": (21, lambda r, t: _compound(r[t - 21:t]), False),
    "LOWVOL_3M": (63, lambda r, t: pstdev(r[t - 63:t]), False),
}

#: The blend of momentum, residual momentum and 1/5-day residual reversal, by reversal weight.
REVERSAL_WEIGHT: dict[str, float] = {
    "MOM_IDIOMOM_IDIOREV1_5": 0.5,  # v7
    "MOM_IDIOMOM_IDIOREV1_5_LOW": 0.125,  # v8: reversal earns less than it costs to trade
}
#: Multi-factor / panel-aware cross-sectional candidates (need, requires_market, highest?).
PANEL_CANDIDATES: frozenset[str] = frozenset({
    "IDIOMOM_12_1",
    "IDIOREV_5D",
    "MOM_IDIOMOM_IDIOREV5",
    *REVERSAL_WEIGHT,
})


def _ranked_scorer(
    name: str, panel: Mapping[str, Any],
) -> tuple[int, Callable[[int, Sequence[str]], list[str]]]:
    """Return `(required_history, ranked_eligible_fn)` ordering eligible symbols best-first."""
    returns = panel["returns"]
    mkt = _market_series(panel) if name in PANEL_CANDIDATES else []

    if name in CANDIDATES:
        need, score, highest = CANDIDATES[name]

        def _score_eligible(t: int, eligible: Sequence[str]) -> list[str]:
            scored = sorted(
                ((score(returns[s], t), s) for s in eligible),
                key=lambda x: ((-x[0] if highest else x[0]), x[1]),
            )
            return [s for _, s in scored]

        return need, _score_eligible

    if name == "IDIOMOM_12_1":
        def _idio_mom_fn(t: int, eligible: Sequence[str]) -> list[str]:
            vals = {s: _idio_mom_12_1(returns[s], mkt, t) for s in eligible}
            return sorted(vals, key=lambda s: (-vals[s], s))

        return 252, _idio_mom_fn

    if name == "IDIOREV_5D":
        def _idio_rev_fn(t: int, eligible: Sequence[str]) -> list[str]:
            vals = {s: _idio_rev_5d(returns[s], mkt, t) for s in eligible}
            return sorted(vals, key=lambda s: (-vals[s], s))

        return 21, _idio_rev_fn

    if name == "MOM_IDIOMOM_IDIOREV5":
        def _mf_rev5_fn(t: int, eligible: Sequence[str]) -> list[str]:
            r_mom = _rank01({s: _compound(returns[s][t - 252:t - 21]) for s in eligible})
            r_idio = _rank01({s: _idio_mom_12_1(returns[s], mkt, t) for s in eligible})
            r_rev = _rank01({s: _idio_rev_5d(returns[s], mkt, t) for s in eligible})
            combo = {s: (r_mom[s] + r_idio[s] + r_rev[s]) / 3.0 for s in eligible}
            return sorted(combo, key=lambda s: (-combo[s], s))

        return 252, _mf_rev5_fn

    if name in REVERSAL_WEIGHT:
        rev = REVERSAL_WEIGHT[name]

        def _mf_rev15_fn(t: int, eligible: Sequence[str]) -> list[str]:
            r_mom = _rank01({s: _compound(returns[s][t - 252:t - 21]) for s in eligible})
            r_idio = _rank01({s: _idio_mom_12_1(returns[s], mkt, t) for s in eligible})
            r_rev1 = _rank01({s: _idio_rev_1d(returns[s], mkt, t) for s in eligible})
            r_rev5 = _rank01({s: _idio_rev_5d(returns[s], mkt, t) for s in eligible})
            combo = {
                s: (r_mom[s] + r_idio[s] + rev * r_rev1[s] + rev * r_rev5[s]) / 3.0
                for s in eligible
            }
            return sorted(combo, key=lambda s: (-combo[s], s))

        return 252, _mf_rev15_fn

    raise KeyError(name)


def selector(
    name: str,
    panel: Mapping[str, Any],
    keep: int = 2,
    *,
    buffer_mult: float = 1.0,
) -> Callable[[int, Sequence[str]], list[str]]:
    """`select(t, members)` for candidate `name`: `len(members)//keep` names by score, eligible only."""
    first = panel["first"]
    need, score_eligible = _ranked_scorer(name, panel)
    held_state: list[str] = []

    def select(t: int, members: Sequence[str]) -> list[str]:
        nonlocal held_state
        eligible = [s for s in members if first[s] <= t - need]
        ranked = score_eligible(t, eligible)
        pick = apply_rank_buffer(ranked, held_state, len(members) // keep, buffer_mult)
        if buffer_mult > 1.0:
            held_state = pick
        return pick

    return select


def overlapping_tranche_series(
    panel: Mapping[str, Any],
    start: int,
    end: int,
    score_name: str,
    *,
    keep: int = 10,
    buffer_mult: float = 1.5,
    tranches: int = 5,
    cost: float = COST,
) -> tuple[list[float], list[float], dict[str, Any]]:
    """Overlapping `tranches`-day staggered weekly portfolios eliminating single-weekday phase luck."""
    if tranches <= 1:
        return selection_series(
            panel, start, end, 1, selector(score_name, panel, keep, buffer_mult=buffer_mult),
        )
    grid, members, returns, first = panel["grid"], panel["members"], panel["returns"], panel["first"]
    need, score_eligible = _ranked_scorer(score_name, panel)
    g = max(j for j, ts in enumerate(grid) if ts <= start)
    sleeves: list[list[str]] = [[] for _ in range(tranches)]
    weights_prev: dict[str, float] = {}
    bench: list[float] = []
    strat: list[float] = []
    turnovers: list[float] = []

    for t in range(start, end):
        while g + 1 < len(grid) and grid[g + 1] <= t:
            g += 1
        current = members[g]
        slot = (t - start) % tranches
        eligible = [s for s in current if first[s] <= t - need]
        ranked = score_eligible(t, eligible)
        k = max(1, len(current) // keep)
        sleeves[slot] = apply_rank_buffer(ranked, sleeves[slot], k, buffer_mult)

        active = [sl for sl in sleeves if sl]
        weights_new: dict[str, float] = {}
        scale = 1.0 / len(active)
        for sl in active:
            w_item = scale / len(sl)
            for sym in sl:
                weights_new[sym] = weights_new.get(sym, 0.0) + w_item
        all_syms = set(weights_prev) | set(weights_new)
        turnover = 0.5 * sum(abs(weights_new.get(s, 0.0) - weights_prev.get(s, 0.0)) for s in all_syms)
        turnovers.append(turnover)
        weights_prev = weights_new

        day_bench = [returns[s][t] for s in current]
        bench.append(sum(day_bench) / len(day_bench))
        gross = sum(w * returns[s][t] for s, w in weights_new.items())
        strat.append(gross - cost * turnover)

    return bench, strat, {
        "rebalances": len(turnovers),
        "mean_turnover": sum(turnovers) / len(turnovers) if turnovers else 0.0,
    }


#: v6 (docs/research/specs/v6-mom-top10.spec): one candidate, the top tenth by MOM_12_1, every
#: membership date, a family of one judged at alpha 0.05/3 per look (three looks, Bonferroni).
V6 = {"MOM_12_1_TOP10": "MOM_12_1"}
V6_KEEP = 10
V6_EVERY = 1
V6_ALPHA = 0.05 / 3

#: v7 (docs/research/specs/v7-multifactor-top10.spec): 5-tranche staggered equal-weight rank blend
#: of MOM_12_1, IDIOMOM_12_1, and IDIOREV_1D/5D with 1.5x rank buffer to control weekday timing & churn.
V7 = {"MOM_IDIOMOM_IDIOREV1_5_TOP10": "MOM_IDIOMOM_IDIOREV1_5"}
V7_KEEP = 10
V7_EVERY = 1
V7_BUFFER = 1.5
V7_TRANCHES = 5
V7_ALPHA = 0.05

#: v8 (docs/research/specs/v8-low-turnover.spec): v7 with a quarter of the reversal weight and a 3x
#: rank buffer, to pay less cost. Charged 10 bps on every dollar bought or sold
#: (live orders measured 8 to 9), which is 0.0020 of one-way turnover (v7 was charged 0.0003).
V8 = {"LOW_TURNOVER_TOP10": "MOM_IDIOMOM_IDIOREV1_5_LOW"}
V8_KEEP = 10
V8_BUFFER = 3.0
V8_TRANCHES = 5
V8_COST = 0.0020


def run_family(
    panel: Mapping[str, Any],
    start: int,
    end: int,
    family: Mapping[str, str] | None = None,
    *,
    every: int = EVERY,
    keep: int = 2,
    buffer_mult: float = 1.0,
    tranches: int = 1,
    alpha: float | None = None,
    cost: float = COST,
) -> dict[str, Any]:
    """Every candidate of `family` (name -> score in CANDIDATES/PANEL_CANDIDATES; default v5) over [start, end).

    Judged together by the x2 rule; `alpha`, when given, also requires the raw two-sided p below
    it (v6: a family of one, so Holm adds nothing and the per-look Bonferroni alpha binds).
    `cost` is per unit of one-way turnover and applies to tranched families only.
    """
    if tranches <= 1 and cost != COST:
        raise ValueError("cost can be set for a tranched family only")
    family = family or {c: c for c in CANDIDATES}
    pairs, stats = {}, {}
    for name, score in family.items():
        if tranches > 1:
            bench, strat, st = overlapping_tranche_series(
                panel, start, end, score, keep=keep, buffer_mult=buffer_mult, tranches=tranches, cost=cost,
            )
        else:
            bench, strat, st = selection_series(
                panel, start, end, every, selector(score, panel, keep, buffer_mult=buffer_mult),
            )
        pairs[name] = (bench, strat)
        stats[name] = st
    verdicts = v4_verdicts(pairs, seed=SEED, ci_floor=0.0)
    out = {}
    for name in family:
        v = verdicts[name]
        proven = v["proven"] and (alpha is None or v["p_two_sided"] < alpha)
        out[name] = {**v, "proven": proven, **stats[name], "annual_excess": v["mean_diff"] * 252,
                     "annual_ci_low": v["ci_low"] * 252,
                     "annual_ci_high": v["ci_high"] * 252, "sessions": end - start,
                     **({"alpha": alpha} if alpha is not None else {})}
    return out


# --- What a one-year holdout can confirm (2026-11-24) ----------------------------------------
#
# The 11-23 placebo study measured power for a selection with ~2%/yr tracking error; the v5
# candidates' development tracking error is 6.4-9.3%/yr, so its power figures do not carry over.
# This measures power on the candidates' own noise: their development difference series
# (candidate minus equal weight), demeaned so it carries no edge, sampled as one contiguous
# window shared by all three (their volatility, autocorrelation and correlation survive), with
# an edge injected in information-ratio units: IR x TE per year. SYNTHETIC injection.

_DIFFS: dict[str, list[float]] = {}


def _init_diffs(diffs: dict[str, list[float]]) -> None:
    global _DIFFS
    _DIFFS = diffs


def tracking_error(d: Sequence[float]) -> float:
    """Annualised population stdev of a daily difference series."""
    return pstdev(d) * 252 ** 0.5


def residual_run(
    diffs: Mapping[str, Sequence[float]], length: int, seed: int, inject_ir: Mapping[str, float]
) -> dict[str, Any]:
    """One simulated holdout: a window of `length` demeaned sessions, `inject_ir[c]` x TE_c added."""
    import random

    n = len(next(iter(diffs.values())))
    start = random.Random(seed).randint(0, n - length)
    pairs = {}
    for c, d in diffs.items():
        mean, te = sum(d) / len(d), tracking_error(d)
        add = inject_ir.get(c, 0.0) * te / 252.0
        pairs[c] = ([0.0] * length, [x - mean + add for x in d[start:start + length]])
    verdicts = v4_verdicts(pairs, seed=seed, ci_floor=0.0)
    return {"seed": seed, "start": start, **{c: {"proven": v["proven"], "annual_excess": v["mean_diff"] * 252}
                                              for c, v in verdicts.items()}}


def _residual_worker(task: tuple[str, int, int, dict[str, float]]) -> tuple[str, dict[str, Any]]:
    key, length, seed, inject = task
    return key, residual_run(_DIFFS, length, seed, inject)


def residual_power(
    diffs: dict[str, list[float]],
    lengths: Sequence[int],
    irs: Sequence[float],
    runs: int,
    *,
    base_seed: int = 20261124,
    workers: int = 16,
) -> dict[str, Any]:
    """PROVEN rates by (mode, length, IR). Mode `all` injects every candidate; `single:<c>` only c.

    Seeds are shared across IRs and modes, so the cells differ only by the injection.
    """
    from autopoiesis.research.gate_calibration import wilson_interval

    modes = {"all": None, **{f"single:{c}": c for c in diffs}}
    tasks = []
    for mode, target in modes.items():
        for n in lengths:
            for ir in irs:
                inject = dict.fromkeys(diffs, ir) if target is None else {target: ir}
                tasks += [(f"{mode}@L={n}@IR={ir:g}", n, base_seed + i, inject) for i in range(runs)]
    rows: dict[str, list[dict[str, Any]]] = {}
    # Pool, not ProcessPoolExecutor: see gate_calibration.run (CPython gh-105829).
    with multiprocessing.get_context("fork").Pool(workers, _init_diffs, (diffs,)) as pool:
        for key, row in pool.imap(_residual_worker, tasks, chunksize=8):
            rows.setdefault(key, []).append(row)
    summary: dict[str, Any] = {}
    for key, rs in rows.items():
        rs.sort(key=lambda r: r["seed"])
        mode = key.split("@", 1)[0]
        judged = list(diffs) if mode == "all" else [mode.split(":", 1)[1]]
        cell: dict[str, Any] = {"runs": len(rs)}
        for c in judged + (["any"] if mode == "all" else []):
            k = sum(1 for r in rs if (any(r[x]["proven"] for x in diffs) if c == "any" else r[c]["proven"]))
            lo, hi = wilson_interval(k, len(rs))
            cell[c] = {"proven": k, "rate": k / len(rs), "wilson_95": [lo, hi]}
        summary[key] = cell
    return {"summary": summary, "rows": rows,
            "tracking_error": {c: tracking_error(d) for c, d in diffs.items()}}
