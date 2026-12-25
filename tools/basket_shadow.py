"""Compare what v7 and v8 would pay to trade, from their weekly targets (research only; no broker).

    make v8-shadow

Both target chains are recomputed from the forward bar cache, so the comparison needs no timer and
gives the same answer whenever it is run. It counts names replaced, never returns: the registered
claim (`docs/research/specs/v8-low-turnover.spec`) is about cost, and reading v8's forward return
here would open a window that nothing has registered.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path
from statistics import mean, stdev
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from autopoiesis.research import prereg, xsection

SPEC = ROOT / "docs" / "research" / "specs" / "v8-low-turnover.spec"
FORWARD = "universe-forward-1Day-adjall"
BPS_PER_DOLLAR = 8.0
WARM_UP_WEEKS = 26
HISTORY_WEEKS = 54  # membership history the residual factors read before the first target
MIN_WEEKS = 12
REQUIRED_SAVING_PCT = 1.5
ARMS = {"v7": ("MOM_IDIOMOM_IDIOREV1_5", xsection.V7_BUFFER),
        "v8": ("MOM_IDIOMOM_IDIOREV1_5_LOW", xsection.V8_BUFFER)}
#: One-sided 95% Student t by degrees of freedom; the normal value would be too kind to 12 weeks.
T95 = {11: 1.796, 12: 1.782, 13: 1.771, 14: 1.761, 15: 1.753}


def week_starts(sessions: Sequence[date]) -> list[date]:
    """The first session of each ISO week, which is when a weekly target takes effect."""
    first: dict[tuple[int, int], date] = {}
    for day in sorted(sessions):
        first.setdefault(day.isocalendar()[:2], day)
    return sorted(first.values())


def replaced(before: Sequence[str], after: Sequence[str]) -> float:
    """One-way turnover of an equal-weight basket: the share of names that are new."""
    return len(set(after) - set(before)) / len(after) if after else 0.0


def weekly_cost_pct(one_way: float, bps: float = BPS_PER_DOLLAR) -> float:
    """Selling the old names and buying the new ones both pay."""
    return 2 * one_way * bps / 100


def judge(v7: Sequence[float], v8: Sequence[float]) -> dict[str, Any]:
    """The registered rule on weekly costs (per cent of the basket)."""
    saving = [a - b for a, b in zip(v7, v8, strict=True)]
    n = len(saving)
    out: dict[str, Any] = {"weeks": n, "required_saving_pct_per_year": REQUIRED_SAVING_PCT}
    if not n:
        return {**out, "verdict": "NOT YET MEASURABLE"}
    out |= {"v7_cost_pct_per_year": round(mean(v7) * 52, 3), "v8_cost_pct_per_year": round(mean(v8) * 52, 3),
            "saving_pct_per_year": round(mean(saving) * 52, 3)}
    if n < MIN_WEEKS:
        return {**out, "verdict": "NOT YET MEASURABLE"}
    half = T95.get(n - 1, 1.796) * stdev(saving) / math.sqrt(n)
    low = (mean(saving) - half) * 52
    return {**out, "lower_bound_pct_per_year": round(low, 3),
            "verdict": "SHOWN" if low >= REQUIRED_SAVING_PCT else "NOT SHOWN"}


def _load(task: tuple[str, str, str]) -> tuple[str, list]:
    from autopoiesis.replay import load_bars

    root, symbol, since = task
    bars = load_bars(Path(root) / f"{symbol}.json") or []
    return symbol, [b for b in bars if b.timestamp.date().isoformat() >= since]


def chains(bars: dict[str, list], first_target: date) -> dict[str, list[tuple[date, list[str]]]]:
    """Each arm's weekly holdings from `first_target` on, both starting empty."""
    from autopoiesis.research.gate_calibration import universe_panel
    from autopoiesis.research.universe import members_at

    sessions = sorted({b.timestamp.date() for series in bars.values() for b in series})
    weeks = [d for d in week_starts(sessions) if d >= first_target - timedelta(weeks=HISTORY_WEEKS)]
    members = {d: m for d in weeks if (m := members_at(d, bars, top_n=500))}
    panel = universe_panel(bars, members, cutoff=sessions[-1] + timedelta(days=1))
    index = {d: i for i, d in enumerate(panel["calendar"])}
    out: dict[str, list[tuple[date, list[str]]]] = {}
    for arm, (score, buffer) in ARMS.items():
        need, rank = xsection._ranked_scorer(score, panel)
        held: list[str] = []
        out[arm] = []
        for day in (d for d in members if d >= first_target):
            t = index[day]
            ranked = rank(t, [s for s in members[day] if panel["first"][s] <= t - need])
            held = xsection.apply_rank_buffer(ranked, held, max(1, len(members[day]) // xsection.V8_KEEP), buffer)
            out[arm].append((day, held))
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--replay-root", type=Path, default=ROOT / "runtime" / "autopoiesis" / "replay")
    p.add_argument("--registry", type=Path, default=None)
    p.add_argument("--workers", type=int, default=16)
    args = p.parse_args(argv)

    ok, problems = prereg.verify(SPEC, args.registry)
    if not ok:
        raise SystemExit("the v8 spec does not match its registration:\n  " + "\n  ".join(problems))
    spec = prereg.load_spec(SPEC)
    opens, closes = (date.fromisoformat(spec[k][:10]) for k in ("window_start_utc", "window_end_utc"))
    first_target = opens - timedelta(weeks=WARM_UP_WEEKS)
    root = args.replay_root / FORWARD
    symbols = json.loads((root / "manifest.json").read_text(encoding="utf-8"))["symbols"]
    since = (first_target - timedelta(weeks=HISTORY_WEEKS + 30)).isoformat()
    with ProcessPoolExecutor(args.workers) as pool:
        bars = {s: b for s, b in pool.map(_load, [(str(root), s, since) for s in symbols], chunksize=64) if b}
    held = chains(bars, first_target)
    costs: dict[str, dict[date, float]] = {
        arm: {day: weekly_cost_pct(replaced(prev, now)) for (_, prev), (day, now) in pairwise(rows)}
        for arm, rows in held.items()
    }
    registered = [d for d in costs["v7"] if opens <= d < closes]
    before = [d for d in costs["v7"] if d < opens]
    result = {
        "spec_sha256": prereg.spec_hash(SPEC), "bps_per_dollar": BPS_PER_DOLLAR,
        "registered_window": judge([costs["v7"][d] for d in registered], [costs["v8"][d] for d in registered]),
        # The weeks before registration are a description of the design, never evidence for it.
        "warm_up_not_evidence": {
            "weeks": len(before),
            **({f"{arm}_cost_pct_per_year": round(mean(costs[arm][d] for d in before) * 52, 3) for arm in ARMS} if before else {}),
        },
        "last_target": max(costs["v7"], default=opens).isoformat(),
    }
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
