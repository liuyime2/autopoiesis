"""Write the forward basket's targets for the next session (research side; sends no order).

    python tools/basket_targets.py [--strategy v6-mom-top10|v7-multifactor-top10|index-total-market] [--replay-root DIR] [--out-dir DIR] [--registry DIR] [--no-update]

The selection is the registered one, not a copy: `research.universe.members_at` (top 500)
and `research.xsection` (`MOM_12_1` for v6; causal `1.5x`-buffered weekly `MOM_IDIOMOM_IDIOREV1_5`
for v7) on a panel of returns before the next session. `index-total-market` selects nothing: it names
two index funds, and the weekly run still extends the bar cache, which the v7/v8 cost comparison reads. The trading path cannot import the research
package (`make verify` enforces it), so the answer crosses over as a file. `src/autopoiesis/basket.py`
reads it, validates it, and trades it through Guardian like any other decision.

Steps:
1. Verify the registered spec against the registry.
2. Seed the forward universe cache from the frozen look-1 set if it is absent; the frozen set is
   never written.
3. Extend the cache to the last settled session (`fetch_universe_bars.update_cache`).
4. Ask the broker calendar for the next session.
5. Write `targets-<next session>.json`, owner-only and exclusive-create. A body sha256 lets the
   reader refuse an edited file.

Run weekly by `basket-targets.timer`. See docs/research/specs/v6-forward-paper.md and
docs/research/specs/v7-forward-paper.md.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

from autopoiesis.basket import (
    BASKET_STRATEGY_ID,
    INDEX_FUNDS,
    INDEX_STRATEGY_ID,
    V7_BASKET_STRATEGY_ID,
    body_sha256,
    load_targets,
)

STRATEGY_ID = BASKET_STRATEGY_ID
NY = ZoneInfo("America/New_York")
SPECS = {
    BASKET_STRATEGY_ID: ROOT / "docs" / "research" / "specs" / "v6-mom-top10.spec",
    V7_BASKET_STRATEGY_ID: ROOT / "docs" / "research" / "specs" / "v7-multifactor-top10.spec",
    INDEX_STRATEGY_ID: ROOT / "docs" / "research" / "specs" / "index-total-market.spec",
}
SPEC = SPECS[BASKET_STRATEGY_ID]
FROZEN = "universe-1Day-adjall"
FORWARD = "universe-forward-1Day-adjall"


#: Sessions of point-in-time membership a residual factor reads (252 for the score, plus slack for
#: the step), and the step the research panel uses.
MEMBERSHIP_SESSIONS = 260
MEMBERSHIP_STEP = 5


def _target_panel(bars_by_symbol: dict, next_session: date) -> tuple[list[str], dict[str, Any]]:
    """(members, panel) for `next_session`, with the membership history the residual factors need.

    `xsection._market_series` is the mean return of that day's members, and is 0 on a day before
    the first membership date. Until 2026-12-24 this tool passed the last date only, so 251 of the
    252 market returns were 0 and the "residual" factors were not residual.
    """
    from autopoiesis.research.gate_calibration import universe_panel
    from autopoiesis.research.universe import members_at

    members = members_at(next_session, bars_by_symbol, top_n=500)
    calendar = sorted({b.timestamp.date() for bars in bars_by_symbol.values() for b in bars
                       if b.timestamp.date() < next_session})
    # Membership on a session is decided from bars before it; the last session is keyed with the
    # members of the session to come, which is not in the calendar yet.
    by_date = {d: members_at(d, bars_by_symbol, top_n=500)
               for d in calendar[-1:-MEMBERSHIP_SESSIONS:-MEMBERSHIP_STEP]}
    by_date[calendar[-1]] = members
    return members, universe_panel(bars_by_symbol, {d: m for d, m in by_date.items() if m}, cutoff=next_session)


def select_targets(
    bars_by_symbol: dict,
    next_session: date,
    *,
    strategy_id: str = STRATEGY_ID,
    prev_held: Sequence[str] = (),
) -> tuple[list[str], list[str]]:
    """(members, held tenth) for `next_session`, from bars strictly before it."""
    if strategy_id == INDEX_STRATEGY_ID:
        return list(INDEX_FUNDS), list(INDEX_FUNDS)
    from autopoiesis.research import xsection
    from autopoiesis.research.gate_calibration import universe_panel
    from autopoiesis.research.universe import members_at

    if strategy_id == BASKET_STRATEGY_ID:
        members = members_at(next_session, bars_by_symbol, top_n=500)
        calendar_last = max(b.timestamp.date() for bars in bars_by_symbol.values() for b in bars
                            if b.timestamp.date() < next_session)
        # `universe_panel` keys members by a calendar session; the selection reads returns before
        # t = len(calendar), the next session, which is not in the calendar yet.
        panel = universe_panel(bars_by_symbol, {calendar_last: members}, cutoff=next_session)
        held = xsection.selector("MOM_12_1", panel, keep=xsection.V6_KEEP)(len(panel["calendar"]), members)
        return members, held
    if strategy_id == V7_BASKET_STRATEGY_ID:
        members, panel = _target_panel(bars_by_symbol, next_session)
        t = len(panel["calendar"])
        need, score_eligible = xsection._ranked_scorer("MOM_IDIOMOM_IDIOREV1_5", panel)
        eligible = [s for s in members if panel["first"][s] <= t - need]
        ranked = score_eligible(t, eligible)
        held = xsection.apply_rank_buffer(
            ranked, prev_held, max(1, len(members) // xsection.V7_KEEP), xsection.V7_BUFFER,
        )
        return members, held
    raise ValueError(f"unsupported basket strategy_id: {strategy_id!r}")


def select_genome_targets(
    bars_by_symbol: dict,
    next_session: date,
    *,
    genome: Any,
    prev_held: Sequence[str] = (),
) -> tuple[list[str], list[str], dict[str, float]]:
    """Compute `(members, held, normalized_weights)` for an arbitrary validated `BasketGenome`."""
    from autopoiesis.research.xsection_evolve import compute_genome_target_weights

    members, panel = _target_panel(bars_by_symbol, next_session)
    t = len(panel["calendar"])
    held, weights = compute_genome_target_weights(panel, t, members, genome, prev_held=prev_held)
    return members, held, weights


def blend_target_weights(
    champion_weights: dict[str, float],
    challenger_weights: dict[str, float],
    *,
    challenger_share: float = 0.2,
    max_targets: int = 60,
) -> tuple[list[str], dict[str, float]]:
    """Combine Champion `(1 - share)` and Challenger `(share)` targets bounded to `max_targets`."""
    if not 0.0 <= challenger_share <= 0.5:
        raise ValueError(f"challenger_share={challenger_share} must be in [0.0, 0.5]")
    champ_share = 1.0 - challenger_share
    combined: dict[str, float] = {}
    for sym, w in champion_weights.items():
        combined[sym] = combined.get(sym, 0.0) + champ_share * float(w)
    for sym, w in challenger_weights.items():
        combined[sym] = combined.get(sym, 0.0) + challenger_share * float(w)
    ordered = sorted(combined.items(), key=lambda kv: (-kv[1], kv[0]))[:max_targets]
    total = sum(w for _, w in ordered)
    normed = {sym: round(w / total, 6) for sym, w in ordered if w > 0.0} if total > 0.0 else {}
    return [sym for sym, _ in ordered if sym in normed], normed


def _prior_held(out_dir: Path, strategy_id: str, effective: date) -> tuple[str, ...]:
    if not out_dir.exists():
        return ()
    state = load_targets(out_dir, effective - timedelta(days=1), expected_strategy_id=strategy_id)
    prev = state.current or (state.earlier[0] if state.earlier else None)
    return prev.symbols if prev is not None else ()


def settled_end(now: datetime) -> date:
    """The last date whose daily bar is settled: today after 17:00 New York, else yesterday."""
    local = now.astimezone(NY)
    return local.date() if local.hour >= 17 else local.date() - timedelta(days=1)


def next_session_after(client, day: date) -> date:
    rows = client.get_calendar(start=(day + timedelta(days=1)).isoformat(),
                               end=(day + timedelta(days=10)).isoformat())
    days = sorted(r.date.date() if isinstance(r.date, datetime) else date.fromisoformat(str(r.date)[:10])
                  for r in rows)
    later = [d for d in days if d > day]
    if not later:
        raise SystemExit(f"the broker calendar has no session in the 10 days after {day}")
    return later[0]


def main(argv: list[str] | None = None) -> int:
    default_strategy = os.environ.get("AUTOPOIESIS_BASKET_STRATEGY", STRATEGY_ID).strip().lower() or STRATEGY_ID
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--strategy", choices=sorted(SPECS), default=default_strategy)
    p.add_argument("--replay-root", type=Path, default=ROOT / "runtime" / "autopoiesis" / "replay")
    p.add_argument("--out-dir", type=Path, default=ROOT / "runtime" / "autopoiesis" / "basket")
    p.add_argument("--registry", type=Path, default=None)
    p.add_argument("--challenger", type=Path, default=None, help="Optional proven BasketGenome JSON for split pool allocation")
    p.add_argument("--challenger-share", type=float, default=0.2, help="Capital fraction allocated to challenger in (0, 0.5]")
    p.add_argument("--no-update", action="store_true", help="use the forward cache as it is")
    args = p.parse_args(argv)

    from autopoiesis.atomicio import narrow_private
    from autopoiesis.replay import load_bars
    from autopoiesis.research import prereg
    from fetch_replay_bars import client_from_env
    from fetch_universe_bars import update_cache

    if args.strategy not in SPECS:  # a default from the environment is not checked against the choices
        raise SystemExit(f"{args.strategy!r} has no registered spec, so no targets are written for it")
    spec_path = SPECS[args.strategy]
    ok, problems = prereg.verify(spec_path, args.registry)
    if not ok:
        raise SystemExit(f"the {args.strategy} spec does not match its registration:\n  " + "\n  ".join(problems))
    t0 = time.monotonic()
    forward = args.replay_root / FORWARD
    if not (forward / "manifest.json").exists():
        shutil.copytree(args.replay_root / FROZEN, forward)
        narrow_private(forward, mode=0o700)
        print(f"seeded {forward} from {FROZEN}")
    client = client_from_env()
    if not args.no_update:
        update_cache(client, forward, settled_end(datetime.now(NY)).isoformat())
    manifest = json.loads((forward / "manifest.json").read_text())
    bars = {s: b for s in manifest["symbols"] if (b := load_bars(forward / f"{s}.json"))}
    as_of = max(b[-1].timestamp.date() for b in bars.values())
    effective = next_session_after(client, as_of)
    prev_held = _prior_held(args.out_dir, args.strategy, effective) if args.strategy == V7_BASKET_STRATEGY_ID else ()
    members, held = select_targets(bars, effective, strategy_id=args.strategy, prev_held=prev_held)
    weights: dict[str, float] | None = None
    components: list[dict[str, Any]] | None = None
    if args.challenger is not None:
        from autopoiesis.basket import MAX_TARGETS
        from autopoiesis.research.xsection_evolve import BasketGenome

        chal_genome = BasketGenome.from_dict(json.loads(args.challenger.read_text(encoding="utf-8")))
        _, chal_held, chal_w = select_genome_targets(bars, effective, genome=chal_genome, prev_held=prev_held)
        champ_w = {sym: 1.0 / len(held) for sym in held} if held else {}
        held, weights = blend_target_weights(
            champ_w, chal_w, challenger_share=args.challenger_share, max_targets=MAX_TARGETS
        )
        components = [
            {"role": "champion", "strategy_id": args.strategy, "share": round(1.0 - args.challenger_share, 4)},
            {"role": "challenger", "genome_id": chal_genome.genome_id, "name": chal_genome.name,
             "share": round(args.challenger_share, 4), "names": len(chal_held)},
        ]

    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    body = {"strategy_id": args.strategy, "as_of": as_of.isoformat(), "effective": effective.isoformat(),
            "symbols": held, "members": len(members), "spec_sha256": prereg.spec_hash(spec_path),
            **({"weights": weights} if weights else {}),
            **({"components": components} if components else {}),
            "universe": {"dir": FORWARD, "set_sha256": manifest["set_sha256"], "end": manifest["end"]},
            "commit": commit, "created_at": datetime.now(NY).isoformat()}
    body["sha256"] = body_sha256(body)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    narrow_private(args.out_dir, mode=0o700)
    path = args.out_dir / f"targets-{effective.isoformat()}.json"
    if path.exists():
        old = json.loads(path.read_text())
        same = old.get("strategy_id") == args.strategy and old.get("symbols") == held
        print(f"{path.name} exists ({'same' if same else 'DIFFERENT'} targets); not rewritten")
        return 0 if same else 1
    with open(path, "x", encoding="utf-8") as fh:
        fh.write(json.dumps(body, indent=1, sort_keys=True) + "\n")
    path.chmod(0o600)
    print(f"{path}: {len(held)} of {len(members)} members, as of {as_of}, effective {effective}, "
          f"{time.monotonic() - t0:.0f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
