"""Replay-driven Recursive Self-Improvement (RSI) candidate discovery & calibration CLI.

Runs strictly over real cached historical bars (defaulting to pre-2025-11-01 dev window
to keep post-2025-11 holdout data unpeeked), evaluates RULE candidates with walk-forward
plus exposure-matched block bootstrap and Holm correction, logs every trial, and can
optionally write passing candidates as PROBATION specs (never ACTIVE).
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
from collections import Counter
from datetime import datetime, timezone
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from autopoiesis.regime import Bar
from autopoiesis.replay import load_bars
from autopoiesis.research.replay_rsi import (
    PASS_REPLAY_RSI,
    calibrate_null_and_signal,
    screen_rule_candidates,
)
from autopoiesis.research.trials import DEFAULT_TRIALS_PATH
from autopoiesis.strategy_engine import StrategyLibrary

DEFAULT_BARS_DIR = pathlib.Path("runtime/autopoiesis/replay")
DEFAULT_CUTOFF = "2025-11-01"
DEFAULT_GLOB = "*_1Day_adjall_*.json"


def _load_symbol_bars(
    bars_dir: pathlib.Path, pattern: str, cutoff: str,
) -> dict[str, list[Bar]]:
    out: dict[str, list[Bar]] = {}
    for fp in sorted(bars_dir.glob(pattern)):
        sym = fp.name.split("_", 1)[0]
        raw = load_bars(fp)
        bars = [
            Bar(b.timestamp, b.close)
            for b in raw
            if not cutoff or b.timestamp.date().isoformat() < cutoff
        ]
        if len(bars) >= 60:
            out[sym] = bars
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bars-dir", type=pathlib.Path, default=DEFAULT_BARS_DIR)
    parser.add_argument("--glob", default=DEFAULT_GLOB)
    parser.add_argument(
        "--cutoff",
        default=DEFAULT_CUTOFF,
        help="Strict upper ISO date bound (exclusive); use '' for full series",
    )
    parser.add_argument("--folds", type=int, default=8)
    parser.add_argument("--min-trades", type=int, default=10)
    parser.add_argument("--trials", type=pathlib.Path, default=DEFAULT_TRIALS_PATH)
    parser.add_argument("--seed", type=int, default=20261127)
    parser.add_argument(
        "--calibrate",
        action="store_true",
        help="Run synthetic E1/E2 permutation calibration on the longest symbol series",
    )
    parser.add_argument("--cal-runs", type=int, default=40)
    parser.add_argument(
        "--admit-dir",
        type=pathlib.Path,
        default=None,
        help="Optional StrategyLibrary dir to write PROBATION specs for PASSES_REPLAY_RSI",
    )
    parser.add_argument("--out", type=pathlib.Path, default=None)
    args = parser.parse_args(argv)

    bars_by_symbol = _load_symbol_bars(args.bars_dir, args.glob, args.cutoff)
    if not bars_by_symbol:
        print(f"No matching bar series >= 60 bars in {args.bars_dir} ({args.glob})", file=sys.stderr)
        return 2

    calibration: dict[str, Any] | None = None
    if args.calibrate:
        longest_sym = max(bars_by_symbol, key=lambda s: len(bars_by_symbol[s]))
        calibration = calibrate_null_and_signal(
            bars_by_symbol[longest_sym],
            null_runs=args.cal_runs,
            signal_runs=args.cal_runs,
            seed=args.seed,
        )
        calibration["base_symbol"] = longest_sym
        calibration["base_bars"] = len(bars_by_symbol[longest_sym])
        print(
            f"Calibration (base={longest_sym}, n={len(bars_by_symbol[longest_sym])}, "
            f"runs={args.cal_runs}): E1={calibration['e1_false_positives']}/{args.cal_runs} "
            f"({calibration['e1_rate']:.1%}), "
            f"E2={calibration['e2_recoveries']}/{args.cal_runs} ({calibration['e2_rate']:.1%})"
        )

    results = screen_rule_candidates(
        bars_by_symbol,
        n_folds=args.folds,
        min_oos_trades=args.min_trades,
        trials_path=args.trials,
        seed=args.seed,
        source_label=f"real_bars_cutoff_{args.cutoff or 'none'}",
    )
    verdicts = Counter(r.verdict for r in results)
    passing = [r for r in results if r.verdict == PASS_REPLAY_RSI]
    print(
        f"Evaluated {len(results)} RULE candidates across {len(bars_by_symbol)} symbols "
        f"(cutoff={args.cutoff or 'none'}): {dict(sorted(verdicts.items()))}"
    )

    admitted: list[str] = []
    if args.admit_dir is not None and passing:
        lib = StrategyLibrary(args.admit_dir)
        for cand in passing:
            if not lib.exists(cand.strategy_id):
                spec = cand.to_spec()
                lib.save(spec)
                admitted.append(spec.strategy_id)
        print(f"Admitted {len(admitted)} PROBATION spec(s) to {args.admit_dir}: {admitted}")

    top_rows = [
        {
            "strategy_id": r.strategy_id,
            "symbol": r.symbol,
            "signal": r.signal,
            "lookback": r.lookback,
            "threshold_pct": r.threshold_pct,
            "mode": "trend" if r.when_above == "BUY" else "reversion",
            "verdict": r.verdict,
            "wf_verdict": r.wf_verdict,
            "oos_return_pct": round(r.oos_return_pct, 4),
            "oos_trades": r.oos_trades,
            "oos_mean_excess": round(r.oos_mean_excess, 6),
            "oos_ci_low": round(r.oos_ci_low, 6),
            "oos_ci_high": round(r.oos_ci_high, 6),
            "p_two_sided": round(r.p_two_sided, 4),
            "holm_p": round(r.holm_p, 4),
        }
        for r in results[:20]
    ]
    print("Top 10 candidates by OOS excess vs exposure-matched B&H:")
    for row in top_rows[:10]:
        print(
            f"  {row['strategy_id']:40s} | {row['verdict']:16s} | "
            f"wf_oos={row['oos_return_pct']:+6.2f}% trades={row['oos_trades']:3d} "
            f"ex={row['oos_mean_excess']:+.5f}/bar p={row['p_two_sided']:.4f} holm={row['holm_p']:.4f}"
        )

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "generated_at": datetime.now(tz=timezone.utc).isoformat(),
            "bars_dir": str(args.bars_dir),
            "glob": args.glob,
            "cutoff": args.cutoff,
            "symbols": {s: len(b) for s, b in sorted(bars_by_symbol.items())},
            "total_candidates": len(results),
            "verdict_counts": dict(sorted(verdicts.items())),
            "passing": [r.strategy_id for r in passing],
            "admitted_probation": admitted,
            "calibration": calibration,
            "top_candidates": top_rows,
        }
        args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote evidence -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
