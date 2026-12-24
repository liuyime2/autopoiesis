"""Causal cross-sectional BasketGenome search, walk-forward screening, and LLM evolution.

Research only (never imported by production trading modules). Evolves structured
cross-sectional factor/construction genomes on survivorship-free daily bars strictly
before each evaluation date, records every tested candidate in an append-only JSONL
ledger to prevent duplicate re-runs and preserve rejected hypotheses, and enforces
statistical validation (`proven` on 1x and 2x transaction costs, positive excess in both
halves of the development window, and risk-adjusted improvement over the champion).
"""

from __future__ import annotations

import hashlib
import json
import math
import multiprocessing
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from statistics import pstdev
from typing import Any, Literal

import requests

from autopoiesis.atomicio import file_lock, narrow_private
from autopoiesis.research import xsection
from autopoiesis.research.gate_calibration import COST, v4_verdicts

FACTOR_MIN_HISTORY: dict[str, int] = {
    "mom_12_1": 252,
    "idio_mom_12_1": 252,
    "idio_rev_1d": 21,
    "idio_rev_5d": 21,
    "low_vol_63": 63,
    "trend_quality_12_1": 252,
    "mom_6_1": 126,
    "rev_10d": 63,
}
BASKET_FACTORS: tuple[str, ...] = tuple(FACTOR_MIN_HISTORY)
DEFAULT_KEEP_CHOICES: tuple[int, ...] = (10, 12, 15, 20)
DEFAULT_TRANCHE_CHOICES: tuple[int, ...] = (1, 5)
DEFAULT_WEIGHTINGS: tuple[Literal["equal", "inv_vol"], ...] = ("equal", "inv_vol")
MIN_BUFFER_MULT = 1.0
MAX_BUFFER_MULT = 2.0
INV_VOL_FLOOR = 0.0025
INV_VOL_MIN_MULT = 0.25
INV_VOL_MAX_MULT = 2.5


@dataclass(frozen=True)
class BasketGenome:
    """Declarative cross-sectional portfolio genome (no executable code)."""

    name: str
    factors: dict[str, float]
    keep: int = 10
    buffer_mult: float = 1.5
    tranches: int = 5
    weighting: Literal["equal", "inv_vol"] = "equal"
    rationale: str = ""

    def canonical_payload(self) -> dict[str, Any]:
        clean = {
            k: round(float(v), 6)
            for k, v in sorted(self.factors.items())
            if float(v) > 0.0
        }
        return {
            "factors": clean,
            "keep": int(self.keep),
            "buffer_mult": round(float(self.buffer_mult), 4),
            "tranches": int(self.tranches),
            "weighting": self.weighting,
        }

    @property
    def genome_id(self) -> str:
        raw = json.dumps(self.canonical_payload(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]

    @property
    def min_history(self) -> int:
        base = 63 if self.weighting == "inv_vol" else 0
        req = max((FACTOR_MIN_HISTORY[f] for f, w in self.factors.items() if w > 0), default=252)
        return max(base, req)

    def to_dict(self) -> dict[str, Any]:
        return {
            "genome_id": self.genome_id,
            "name": self.name,
            **self.canonical_payload(),
            "rationale": self.rationale,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> BasketGenome:
        raw_factors = raw.get("factors")
        if not isinstance(raw_factors, Mapping):
            raise ValueError("genome factors must be a mapping")
        cleaned: dict[str, float] = {}
        for key, val in raw_factors.items():
            name = str(key)
            if name not in FACTOR_MIN_HISTORY:
                raise ValueError(f"unsupported factor {name!r}")
            weight = float(val)
            if not math.isfinite(weight) or weight < 0.0:
                raise ValueError(f"factor weight for {name!r} must be finite and >= 0")
            if weight > 0.0:
                cleaned[name] = round(weight, 6)
        if not cleaned:
            raise ValueError("genome must include at least one strictly positive factor weight")
        keep = int(raw.get("keep", 10))
        if not 4 <= keep <= 40:
            raise ValueError(f"keep={keep} outside [4, 40]")
        buf = float(raw.get("buffer_mult", 1.5))
        if not math.isfinite(buf) or not (MIN_BUFFER_MULT <= buf <= MAX_BUFFER_MULT):
            raise ValueError(f"buffer_mult={buf} outside [{MIN_BUFFER_MULT}, {MAX_BUFFER_MULT}]")
        tranches = int(raw.get("tranches", 5))
        if tranches not in (1, 3, 5):
            raise ValueError(f"tranches={tranches} must be 1, 3, or 5")
        weighting = str(raw.get("weighting", "equal"))
        if weighting not in ("equal", "inv_vol"):
            raise ValueError(f"weighting={weighting!r} must be 'equal' or 'inv_vol'")
        name = str(raw.get("name") or f"basket-{keep}-{weighting}").strip()[:80]
        rationale = str(raw.get("rationale") or "").strip()[:400]
        return cls(
            name=name,
            factors=cleaned,
            keep=keep,
            buffer_mult=round(buf, 4),
            tranches=tranches,
            weighting="inv_vol" if weighting == "inv_vol" else "equal",
            rationale=rationale,
        )


def v7_baseline_genome() -> BasketGenome:
    """Exact BasketGenome representation of production champion `v7-multifactor-top10`."""
    return BasketGenome(
        name="v7-multifactor-top10",
        factors={
            "mom_12_1": 1.0,
            "idio_mom_12_1": 1.0,
            "idio_rev_1d": 0.5,
            "idio_rev_5d": 0.5,
        },
        keep=xsection.V7_KEEP,
        buffer_mult=xsection.V7_BUFFER,
        tranches=xsection.V7_TRANCHES,
        weighting="equal",
        rationale="v7 registered baseline champion",
    )


def _compute_symbol_factor_series(
    args: tuple[str, Sequence[float], int, Sequence[float], int, int],
) -> tuple[str, dict[str, dict[int, float]], dict[int, float]]:
    sym, r, first_idx, mkt, start, end = args
    raw: dict[str, dict[int, float]] = {f: {} for f in BASKET_FACTORS}
    vol63: dict[int, float] = {}
    t0 = max(start, first_idx)
    for t in range(t0, end):
        age = t - first_idx
        if age >= 63:
            v63 = max(1e-6, pstdev(r[t - 63 : t]))
            vol63[t] = v63
            raw["low_vol_63"][t] = -v63
            raw["rev_10d"][t] = -xsection._compound(r[t - 10 : t]) / v63
        if age >= 21:
            raw["idio_rev_1d"][t] = xsection._idio_rev_1d(r, mkt, t)
            raw["idio_rev_5d"][t] = xsection._idio_rev_5d(r, mkt, t)
        if age >= 126:
            raw["mom_6_1"][t] = xsection._compound(r[t - 126 : t - 21])
        if age >= 252:
            m12 = xsection._compound(r[t - 252 : t - 21])
            raw["mom_12_1"][t] = m12
            raw["idio_mom_12_1"][t] = xsection._idio_mom_12_1(r, mkt, t)
            raw["trend_quality_12_1"][t] = m12 / vol63[t]
    return sym, raw, vol63


class CausalPanelCache:
    """Strictly causal factor values and 63-day realized volatilities over `[start, end)`."""

    def __init__(
        self,
        panel: Mapping[str, Any],
        start: int,
        end: int,
        raw: dict[str, dict[str, dict[int, float]]],
        vol63: dict[str, dict[int, float]],
    ) -> None:
        self.panel = panel
        self.start = start
        self.end = end
        self.raw = raw
        self.vol63 = vol63

    @classmethod
    def build(
        cls, panel: Mapping[str, Any], start: int, end: int, *, workers: int = 8
    ) -> CausalPanelCache:
        mkt = xsection._market_series(panel)
        returns = panel["returns"]
        first = panel["first"]
        tasks = [
            (sym, returns[sym], first[sym], mkt, start, end)
            for sym in sorted(returns)
        ]
        raw: dict[str, dict[str, dict[int, float]]] = {f: {} for f in BASKET_FACTORS}
        vol63: dict[str, dict[int, float]] = {}
        if workers > 1 and len(tasks) >= 32:
            with multiprocessing.get_context("fork").Pool(workers) as pool:
                rows = pool.map(_compute_symbol_factor_series, tasks, chunksize=16)
        else:
            rows = [_compute_symbol_factor_series(task) for task in tasks]
        for sym, sym_raw, sym_vol in rows:
            vol63[sym] = sym_vol
            for fname, mapping in sym_raw.items():
                raw[fname][sym] = mapping
        return cls(panel, start, end, raw, vol63)

    def score_eligible(
        self, genome: BasketGenome, t: int, eligible: Sequence[str]
    ) -> list[str]:
        if not eligible:
            return []
        active_factors = [(f, float(w)) for f, w in genome.factors.items() if w > 0.0]
        total_w = sum(w for _, w in active_factors)
        combo: dict[str, float] = dict.fromkeys(eligible, 0.0)
        for fname, weight in active_factors:
            f_map = self.raw[fname]
            ranks = xsection._rank01({s: f_map[s][t] for s in eligible})
            for sym in eligible:
                combo[sym] += weight * ranks[sym]
        for sym in eligible:
            combo[sym] /= total_w
        return sorted(combo, key=lambda s: (-combo[s], s))


def _slice_weights(
    members: Sequence[str],
    *,
    scale: float,
    weighting: Literal["equal", "inv_vol"],
    vol_lookup: Callable[[str], float],
) -> dict[str, float]:
    if not members:
        return {}
    if weighting == "equal":
        w = scale / len(members)
        return dict.fromkeys(members, w)
    raw = {s: 1.0 / max(INV_VOL_FLOOR, vol_lookup(s)) for s in members}
    mean_inv = sum(raw.values()) / len(members)
    if mean_inv <= 0.0:
        w = scale / len(members)
        return dict.fromkeys(members, w)
    lo = INV_VOL_MIN_MULT * mean_inv
    hi = INV_VOL_MAX_MULT * mean_inv
    clipped = {s: min(hi, max(lo, v)) for s, v in raw.items()}
    tot = sum(clipped.values())
    if tot <= 0.0:
        w = scale / len(members)
        return dict.fromkeys(members, w)
    return {s: scale * (val / tot) for s, val in clipped.items()}


def compute_genome_target_weights(
    panel: Mapping[str, Any],
    t: int,
    members: Sequence[str],
    genome: BasketGenome,
    *,
    prev_held: Sequence[str] = (),
) -> tuple[list[str], dict[str, float]]:
    """Compute held symbols and normalized `[0, 1]` portfolio weights for one rebalance session."""
    mkt = xsection._market_series(panel)
    returns = panel["returns"]
    first = panel["first"]
    need = genome.min_history
    eligible = [s for s in members if first.get(s, t + 1) <= t - need]
    if not eligible:
        return [], {}
    active_factors = [(f, float(w)) for f, w in genome.factors.items() if w > 0.0]
    total_w = sum(w for _, w in active_factors)
    combo: dict[str, float] = dict.fromkeys(eligible, 0.0)
    vol63 = {
        s: max(1e-6, pstdev(returns[s][t - 63 : t]))
        for s in eligible
        if genome.weighting == "inv_vol" or "low_vol_63" in genome.factors
        or "trend_quality_12_1" in genome.factors or "rev_10d" in genome.factors
    }
    for fname, weight in active_factors:
        values: dict[str, float] = {}
        for s in eligible:
            r = returns[s]
            if fname == "mom_12_1":
                values[s] = xsection._compound(r[t - 252 : t - 21])
            elif fname == "idio_mom_12_1":
                values[s] = xsection._idio_mom_12_1(r, mkt, t)
            elif fname == "idio_rev_1d":
                values[s] = xsection._idio_rev_1d(r, mkt, t)
            elif fname == "idio_rev_5d":
                values[s] = xsection._idio_rev_5d(r, mkt, t)
            elif fname == "low_vol_63":
                values[s] = -vol63[s]
            elif fname == "trend_quality_12_1":
                values[s] = xsection._compound(r[t - 252 : t - 21]) / vol63[s]
            elif fname == "mom_6_1":
                values[s] = xsection._compound(r[t - 126 : t - 21])
            elif fname == "rev_10d":
                values[s] = -xsection._compound(r[t - 10 : t]) / vol63[s]
        ranks = xsection._rank01(values)
        for s in eligible:
            combo[s] += weight * ranks[s]
    for s in eligible:
        combo[s] /= total_w
    ranked = sorted(combo, key=lambda s: (-combo[s], s))
    k = max(1, len(members) // genome.keep)
    held = xsection.apply_rank_buffer(ranked, prev_held, k, genome.buffer_mult)
    weights = _slice_weights(
        held,
        scale=1.0,
        weighting=genome.weighting,
        vol_lookup=lambda sym: vol63.get(sym, max(1e-6, pstdev(returns[sym][t - 63 : t]))),
    )
    return held, weights


def simulate_genome_series(
    cache: CausalPanelCache,
    genome: BasketGenome,
    *,
    cost: float = COST,
) -> tuple[list[float], list[float], dict[str, float]]:
    """Simulate daily staggered-tranche portfolio returns with exact transaction costs."""
    panel = cache.panel
    start, end = cache.start, cache.end
    grid, members, returns, first = (
        panel["grid"],
        panel["members"],
        panel["returns"],
        panel["first"],
    )
    need = genome.min_history
    g = max(j for j, ts in enumerate(grid) if ts <= start)
    sleeves: list[list[str]] = [[] for _ in range(genome.tranches)]
    weights_prev: dict[str, float] = {}
    bench: list[float] = []
    strat: list[float] = []
    turnovers: list[float] = []

    for t in range(start, end):
        while g + 1 < len(grid) and grid[g + 1] <= t:
            g += 1
        current = members[g]
        slot = (t - start) % genome.tranches
        eligible = [s for s in current if first[s] <= t - need]
        ranked = cache.score_eligible(genome, t, eligible)
        k = max(1, len(current) // genome.keep)
        sleeves[slot] = xsection.apply_rank_buffer(ranked, sleeves[slot], k, genome.buffer_mult)

        def _vol_at_t(sym: str, idx: int = t) -> float:
            return cache.vol63.get(sym, {}).get(idx, INV_VOL_FLOOR)

        active = [sl for sl in sleeves if sl]
        weights_new: dict[str, float] = {}
        scale = 1.0 / len(active)
        for sl in active:
            slice_w = _slice_weights(
                sl,
                scale=scale,
                weighting=genome.weighting,
                vol_lookup=_vol_at_t,
            )
            for sym, w_val in slice_w.items():
                weights_new[sym] = weights_new.get(sym, 0.0) + w_val

        all_syms = set(weights_prev) | set(weights_new)
        turnover = 0.5 * sum(
            abs(weights_new.get(s, 0.0) - weights_prev.get(s, 0.0)) for s in all_syms
        )
        turnovers.append(turnover)
        weights_prev = weights_new

        day_bench = [returns[s][t] for s in current]
        bench.append(sum(day_bench) / len(day_bench))
        gross = sum(w * returns[s][t] for s, w in weights_new.items())
        strat.append(gross - cost * turnover)

    return bench, strat, {
        "rebalances": float(len(turnovers)),
        "mean_turnover": sum(turnovers) / len(turnovers) if turnovers else 0.0,
    }


def _equity_metrics(series: Sequence[float]) -> dict[str, float]:
    if not series:
        return {"annual_return": 0.0, "sharpe": 0.0, "max_drawdown": 0.0}
    mean_r = sum(series) / len(series)
    vol = pstdev(series)
    sharpe = (mean_r / vol) * math.sqrt(252.0) if vol > 1e-12 else 0.0
    eq = 1.0
    peak = 1.0
    max_dd = 0.0
    for r in series:
        eq *= 1.0 + r
        if eq > peak:
            peak = eq
        dd = (eq / peak) - 1.0
        if dd < max_dd:
            max_dd = dd
    return {
        "annual_return": mean_r * 252.0,
        "sharpe": sharpe,
        "max_drawdown": max_dd,
    }


def _correlation(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if sx <= 1e-12 or sy <= 1e-12:
        return None
    return cov / (sx * sy)


def evaluate_basket_genome(
    cache: CausalPanelCache,
    genome: BasketGenome,
    *,
    alpha: float = xsection.V7_ALPHA,
    cost: float = COST,
    champion_metrics: Mapping[str, Any] | None = None,
    champion_diffs: Sequence[float] | None = None,
) -> tuple[dict[str, Any], list[float]]:
    """Evaluate a BasketGenome on 1x & 2x cost, half-splits, and champion hurdle."""
    bench, strat_1x, stats = simulate_genome_series(cache, genome, cost=cost)
    _, strat_2x, _ = simulate_genome_series(cache, genome, cost=2.0 * cost)

    v1 = v4_verdicts({"c": (bench, strat_1x)}, seed=xsection.SEED, ci_floor=0.0)["c"]
    v2 = v4_verdicts({"c": (bench, strat_2x)}, seed=xsection.SEED, ci_floor=0.0)["c"]
    proven_1x = bool(v1["proven"]) and float(v1["p_two_sided"]) < alpha
    proven_2x = bool(v2["proven"]) and float(v2["p_two_sided"]) < alpha

    diffs_1x = [s - b for b, s in zip(bench, strat_1x, strict=True)]
    te = xsection.tracking_error(diffs_1x)
    annual_excess = float(v1["mean_diff"]) * 252.0
    ir = annual_excess / te if te > 1e-12 else 0.0

    mid = len(diffs_1x) // 2
    h1_diffs = diffs_1x[:mid]
    h2_diffs = diffs_1x[mid:]
    h1_excess = (sum(h1_diffs) / len(h1_diffs)) * 252.0 if h1_diffs else 0.0
    h2_excess = (sum(h2_diffs) / len(h2_diffs)) * 252.0 if h2_diffs else 0.0
    h1_te = xsection.tracking_error(h1_diffs) if h1_diffs else 0.0
    h2_te = xsection.tracking_error(h2_diffs) if h2_diffs else 0.0
    h1_ir = h1_excess / h1_te if h1_te > 1e-12 else 0.0
    h2_ir = h2_excess / h2_te if h2_te > 1e-12 else 0.0

    eq_m = _equity_metrics(strat_1x)
    corr_champ = _correlation(diffs_1x, champion_diffs) if champion_diffs else None

    beats_champion = False
    reasons: list[str] = []
    if not proven_1x:
        reasons.append(f"not proven at 1x cost (p={v1['p_two_sided']:.4f})")
    if not proven_2x:
        reasons.append(f"fails 2x cost check (p={v2['p_two_sided']:.4f})")
    if not (h1_excess > 0.0 and h2_excess > 0.0):
        reasons.append(f"split instability (H1={h1_excess:+.2%}, H2={h2_excess:+.2%})")
    if not reasons and champion_metrics is not None:
        c_ir = float(champion_metrics.get("ir", 0.0))
        c_dd = float(champion_metrics.get("max_drawdown", -1.0))
        c_sharpe = float(champion_metrics.get("sharpe", 0.0))
        if (
            (ir >= c_ir and (ir > c_ir + 0.01 or eq_m["max_drawdown"] > c_dd))
            or (
                ir >= c_ir * 0.98
                and eq_m["max_drawdown"] > c_dd + 0.01
                and eq_m["sharpe"] >= c_sharpe
            )
        ):
            beats_champion = True
        else:
            reasons.append(
                f"below champion hurdle (IR={ir:.3f} vs {c_ir:.3f}, "
                f"DD={eq_m['max_drawdown']:.2%} vs {c_dd:.2%})"
            )

    verdict_reason = "CLEARS_CHALLENGER_GATE" if beats_champion else ("; ".join(reasons) or "PROVEN_BASELINE")
    row: dict[str, Any] = {
        **genome.to_dict(),
        "sessions": len(diffs_1x),
        "rebalances": int(stats["rebalances"]),
        "mean_turnover": round(float(stats["mean_turnover"]), 6),
        "annual_excess": round(annual_excess, 6),
        "annual_ci_low": round(float(v1["ci_low"]) * 252.0, 6),
        "annual_ci_high": round(float(v1["ci_high"]) * 252.0, 6),
        "tracking_error": round(te, 6),
        "ir": round(ir, 4),
        "p_two_sided": round(float(v1["p_two_sided"]), 6),
        "proven_1x": proven_1x,
        "p_two_sided_2x": round(float(v2["p_two_sided"]), 6),
        "annual_excess_2x": round(float(v2["mean_diff"]) * 252.0, 6),
        "proven_2x": proven_2x,
        "h1_annual_excess": round(h1_excess, 6),
        "h2_annual_excess": round(h2_excess, 6),
        "h1_ir": round(h1_ir, 4),
        "h2_ir": round(h2_ir, 4),
        "sharpe": round(eq_m["sharpe"], 4),
        "max_drawdown": round(eq_m["max_drawdown"], 6),
        "excess_corr_vs_champion": round(corr_champ, 4) if corr_champ is not None else None,
        "beats_champion": beats_champion,
        "verdict_reason": verdict_reason,
    }
    return row, diffs_1x


def load_basket_trials(ledger_path: Path) -> list[dict[str, Any]]:
    if not ledger_path.exists():
        return []
    out: list[dict[str, Any]] = []
    for line in ledger_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        try:
            row = json.loads(s)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and row.get("genome_id"):
            out.append(row)
    return out


def append_basket_trial(ledger_path: Path, row: Mapping[str, Any]) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    narrow_private(ledger_path.parent, mode=0o700)
    with file_lock(ledger_path.with_suffix(".lock")):
        with ledger_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(dict(row), sort_keys=True) + "\n")
        narrow_private(ledger_path, mode=0o600)


def load_fast_universe_panel(
    udir: Path,
    cutoff: Any,
    *,
    top_n: int = 500,
    grid_step: int = 5,
    workers: int = 8,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load `universe_panel` reading only cached ever-member + SPY symbols when cache exists."""
    from autopoiesis.replay import load_bars
    from autopoiesis.research import gate_calibration as gc

    manifest = json.loads((udir / "manifest.json").read_text(encoding="utf-8"))
    set_sha = manifest["set_sha256"]
    cache = (
        udir.parent
        / f"universe-membership-{set_sha[:12]}-{cutoff.isoformat()}-top{top_n}-step{grid_step}.json"
    )
    if not cache.exists():
        from run_gate_calibration import load_universe_panel

        return load_universe_panel(udir, cutoff, top_n, grid_step, workers)

    t0 = time.monotonic()
    raw_members = {
        d: m for d, m in json.loads(cache.read_text(encoding="utf-8"))["members"].items() if m
    }
    members = {datetime.fromisoformat(d).date(): m for d, m in raw_members.items()}
    needed_syms = sorted({s for syms in members.values() for s in syms} | {"SPY"})
    bars = {
        s: [b for b in load_bars(udir / f"{s}.json") if b.timestamp.date() < cutoff]
        for s in needed_syms
        if (udir / f"{s}.json").exists()
    }
    bars = {s: b for s, b in bars.items() if b}
    load_s = time.monotonic() - t0
    panel = gc.universe_panel(bars, members, cutoff)
    sizes = [len(m) for m in panel["members"]]
    facts = {
        "dir": str(udir),
        "set_sha256": set_sha,
        "cutoff": cutoff.isoformat(),
        "top_n": top_n,
        "grid_step": grid_step,
        "sessions": len(panel["calendar"]),
        "first_session": panel["calendar"][0].isoformat(),
        "last_session": panel["calendar"][-1].isoformat(),
        "membership_dates": len(panel["grid"]),
        "first_membership": panel["calendar"][panel["grid"][0]].isoformat(),
        "members_min": min(sizes),
        "members_max": max(sizes),
        "ever_members": len(panel["returns"]),
        "membership_cache": cache.name,
        "seconds": {"load": round(load_s, 2), "membership": 0.0},
    }
    return panel, facts


def _basket_proposal_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "required": [
            "name",
            "factors",
            "keep",
            "buffer_mult",
            "tranches",
            "weighting",
            "rationale",
        ],
        "properties": {
            "name": {"type": "string"},
            "factors": {
                "type": "object",
                "properties": {name: {"type": "number"} for name in BASKET_FACTORS},
            },
            "keep": {"type": "integer", "enum": [8, 10, 12, 15, 20]},
            "buffer_mult": {"type": "number"},
            "tranches": {"type": "integer", "enum": [1, 3, 5]},
            "weighting": {"type": "string", "enum": ["equal", "inv_vol"]},
            "rationale": {"type": "string"},
        },
    }


def _ollama_basket_transport(
    base_url: str, model: str, think: str = "false", timeout: int = 240
) -> Callable[[str, dict[str, Any]], str]:
    url = f"{base_url.rstrip('/')}/api/chat"

    def _call(prompt: str, schema: dict[str, Any]) -> str:
        resp = requests.post(
            url,
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "stream": False,
                "format": schema,
                "think": False if think.lower() == "false" else think,
                "options": {"num_ctx": 8192, "temperature": 0.2},
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        body = resp.json()
        return str((body.get("message") or {}).get("content") or "")

    return _call


def propose_basket_genomes(
    *,
    champion_metrics: Mapping[str, Any],
    prior_trials: Sequence[Mapping[str, Any]],
    count: int = 1,
    transport: Callable[[str, dict[str, Any]], str] | None = None,
    base_url: str = "http://127.0.0.1:11434",
    model: str = "gemma4:e4b",
    think: str = "false",
    max_retries: int = 1,
) -> list[BasketGenome]:
    """Generate distinct schema-constrained BasketGenome challenger hypotheses from prior trials."""
    call = transport or _ollama_basket_transport(base_url, model, think=think)
    seen_ids = {str(row.get("genome_id")) for row in prior_trials if row.get("genome_id")}
    recent_trials = [
        {
            "genome_id": r.get("genome_id"),
            "name": r.get("name"),
            "factors": r.get("factors"),
            "keep": r.get("keep"),
            "weighting": r.get("weighting"),
            "ir": r.get("ir"),
            "annual_excess": r.get("annual_excess"),
            "max_drawdown": r.get("max_drawdown"),
            "verdict_reason": r.get("verdict_reason"),
        }
        for r in list(prior_trials)[-8:]
    ]
    proposed: list[BasketGenome] = []
    schema = _basket_proposal_schema()

    for _ in range(count):
        rejection = ""
        for _attempt in range(1 + max_retries):
            ctx = {
                "available_factors": list(BASKET_FACTORS),
                "champion": {
                    "name": champion_metrics.get("name"),
                    "factors": champion_metrics.get("factors"),
                    "ir": champion_metrics.get("ir"),
                    "annual_excess": champion_metrics.get("annual_excess"),
                    "sharpe": champion_metrics.get("sharpe"),
                    "max_drawdown": champion_metrics.get("max_drawdown"),
                    "mean_turnover": champion_metrics.get("mean_turnover"),
                },
                "tested_genome_ids": sorted(seen_ids),
                "recent_trials": recent_trials,
            }
            prompt = (
                (f"PRIOR OUTPUT REJECTED: {rejection}. Choose a different factor blend or weighting. " if rejection else "")
                + "You are a quantitative equity research agent. Propose ONE cross-sectional BasketGenome challenger "
                "aimed at improving risk-adjusted excess return (IR, Sharpe, or Max Drawdown) over the champion "
                "using only factors from available_factors. Do NOT repeat any genome in tested_genome_ids or recent_trials. "
                + json.dumps(ctx, separators=(",", ":"))
            )
            raw = call(prompt, schema)
            try:
                genome = BasketGenome.from_dict(json.loads(raw))
            except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
                rejection = f"invalid schema/bounds: {exc}"
                continue
            if genome.genome_id in seen_ids:
                rejection = f"genome_id {genome.genome_id} already tested; vary factors or weighting"
                continue
            seen_ids.add(genome.genome_id)
            proposed.append(genome)
            recent_trials.append(genome.to_dict())
            break
    return proposed


def default_dev_sweep_genomes() -> list[BasketGenome]:
    """Principled non-arbitrary cross-sectional hypotheses extending v7 cleanly."""
    return [
        BasketGenome(
            name="v7-inv-vol",
            factors={"mom_12_1": 1.0, "idio_mom_12_1": 1.0, "idio_rev_1d": 0.5, "idio_rev_5d": 0.5},
            keep=10,
            buffer_mult=1.5,
            tranches=5,
            weighting="inv_vol",
            rationale="v7 signals with causal 63d inverse-volatility position sizing to cut tail drawdown",
        ),
        BasketGenome(
            name="v7-plus-lowvol",
            factors={
                "mom_12_1": 1.0,
                "idio_mom_12_1": 1.0,
                "idio_rev_1d": 0.5,
                "idio_rev_5d": 0.5,
                "low_vol_63": 0.5,
            },
            keep=10,
            buffer_mult=1.5,
            tranches=5,
            weighting="equal",
            rationale="blend causal 63d low-volatility factor alongside v7 signals",
        ),
        BasketGenome(
            name="v7-plus-lowvol-invvol",
            factors={
                "mom_12_1": 1.0,
                "idio_mom_12_1": 1.0,
                "idio_rev_1d": 0.5,
                "idio_rev_5d": 0.5,
                "low_vol_63": 0.5,
            },
            keep=10,
            buffer_mult=1.5,
            tranches=5,
            weighting="inv_vol",
            rationale="blend 63d low-volatility with v7 and inverse-vol weighting",
        ),
        BasketGenome(
            name="trendq-idiomom-rev",
            factors={
                "trend_quality_12_1": 1.0,
                "idio_mom_12_1": 1.0,
                "idio_rev_1d": 0.5,
                "idio_rev_5d": 0.5,
            },
            keep=10,
            buffer_mult=1.5,
            tranches=5,
            weighting="equal",
            rationale="replace raw MOM_12_1 with vol-adjusted trend_quality_12_1",
        ),
        BasketGenome(
            name="trendq-idiomom-rev-invvol",
            factors={
                "trend_quality_12_1": 1.0,
                "idio_mom_12_1": 1.0,
                "idio_rev_1d": 0.5,
                "idio_rev_5d": 0.5,
            },
            keep=10,
            buffer_mult=1.5,
            tranches=5,
            weighting="inv_vol",
            rationale="vol-adjusted trend_quality_12_1 + inverse-vol weighting",
        ),
        BasketGenome(
            name="v7-with-mom6",
            factors={
                "mom_12_1": 0.5,
                "mom_6_1": 0.5,
                "idio_mom_12_1": 1.0,
                "idio_rev_1d": 0.5,
                "idio_rev_5d": 0.5,
            },
            keep=10,
            buffer_mult=1.5,
            tranches=5,
            weighting="equal",
            rationale="diversify raw momentum across 12-1 and 6-1 horizons",
        ),
    ]


def utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()
