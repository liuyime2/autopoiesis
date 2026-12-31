"""Judge one registered signal on every member, with common risk removed (research only; no broker).

    python tools/signal_breadth.py --phase dev     --spec docs/research/specs/<spec>
    python tools/signal_breadth.py --phase confirm --spec docs/research/specs/<spec>
    python tools/signal_breadth.py --phase calibrate
    python tools/signal_breadth.py --phase summary

The spec must be byte-identical to its registration and carries the signal as JSON in `signal:`,
so nothing a model writes is run. `dev` reads 2021-08-02..2025-10-31 and passes below 5% divided
by the spec's `trials_in_family`. `confirm` reads 2017-01-04..2021-07-30, history no design here
has used. It is refused unless `dev` passed, and each spec may open it **once**: the attempt is
written to the ledger before a return is read, so a crash uses it up too. `summary` corrects the
confirmations for how many were opened (Holm).

Every attempt goes to `runtime/autopoiesis/breadth_trials.jsonl`. It is a separate ledger from
`signal_trials.jsonl`, which the running daemon reads to admit strategies.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

# Before numpy loads: many small decompositions run slower on every core of a shared host than on a few.
for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_name, "4")

from autopoiesis.research import breadth, prereg
from autopoiesis.research.statistics import holm_adjust
from autopoiesis.research.trials import read_trials, record_trial, trial_session

REPLAY = ROOT / "runtime" / "autopoiesis" / "replay"
LEDGER = ROOT / "runtime" / "autopoiesis" / "breadth_trials.jsonl"
#: phase -> (cache, raw cache for the price rule, bars read before, first session, last session)
PHASES = {
    # As listed then. Until 2026-12-30 this read `universe-1Day-adjall`, which has no company that failed (SIVB, FRC, BBBY, WE ...) and no raw prices.
    # Until then neither set had the wrong adjustments taken out (Novartis -82% in a day), and renamed companies lost what they filed before.
    # A result registered before that day was measured on the older folders, which are kept.
    "dev": ("universe-2020-v2-all", "universe-2020-v2-raw", date(2025, 11, 1), date(2021, 8, 2), date(2025, 10, 31)),
    "confirm": ("universe-2016-v2-all", "universe-2016-v2-raw", date(2021, 7, 31), date(2017, 1, 4), date(2021, 7, 30)),  # 2017-01-03 has a session too little before it
}
LEVEL = 0.05


def load(phase: str, replay: Path, workers: int = 16, ranks: tuple[int, int] = (0, breadth.TOP_N)) -> tuple[breadth.Panel, int, int]:
    cache, raw, before, first, last = PHASES[phase]
    panel = breadth.load_panel(replay / cache, before, raw_cache=replay / raw if raw else None,
                               workers=workers, ranks=ranks)
    inside = [i for i, d in enumerate(panel.calendar) if first <= d <= last]
    return panel, inside[0], inside[-1] + 1


def refusal(phase: str, sha: str, rows: list[dict]) -> str | None:
    """Why this phase may not be opened for this spec, or None."""
    mine = [r for r in rows if r.get("spec_sha256") == sha]
    if phase == "confirm":
        if any(r.get("phase") == "confirm" for r in mine):
            return "the confirmation window was already opened for this spec; it is not read twice"
        if not any(r.get("phase") == "dev" and r.get("verdict") == "PASS" for r in mine):
            return "the spec has not passed on dev, so there is nothing to confirm"
    return None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--phase", choices=[*PHASES, "calibrate", "summary"], required=True)
    p.add_argument("--spec", type=Path)
    p.add_argument("--registry", type=Path, default=None)
    p.add_argument("--replay", type=Path, default=REPLAY)
    p.add_argument("--ledger", type=Path, default=LEDGER)
    p.add_argument("--paths", type=int, default=400)
    args = p.parse_args(argv)
    if args.phase == "summary":
        rows = [r for r in read_trials(args.ledger, strict=True) if r.get("phase") == "confirm" and "p_one_sided" in r]
        for r, q in zip(rows, holm_adjust([r["p_one_sided"] for r in rows]), strict=True):
            print(f"{r['name']}: {r['annual_pct']:+.2f}%/yr, p {r['p_one_sided']:.4f}, Holm over {len(rows)} {q:.4f}, "
                  f"{'CONFIRMED' if q < LEVEL else 'NOT CONFIRMED'}")
        return 0
    if args.phase == "calibrate":
        panel, start, end = load("dev", args.replay)
        rates = breadth.calibrate(panel, start, end, edges=(0, 2, 5, 10), paths=args.paths, seed=20261225)
        print(f"REAL returns, SYNTHETIC effect; {args.paths} paths, one-sided {LEVEL:.0%}. Share judged positive when the "
              "top tenth earns this much more a year: " + ", ".join(f"{e}%: {v:.1%}" for e, v in rates.items()))
        return 0

    if args.spec is None:
        p.error("--spec is required")
    spec, sha, _ = prereg.load_verified_spec(args.spec, args.registry)
    signal = breadth.parse_signal(spec["signal"])
    tried = int(spec["trials_in_family"])
    row = {"name": args.spec.stem, "spec_sha256": sha, "family": spec["family"], "signal": signal, "phase": args.phase}
    with trial_session(args.ledger):
        reason = refusal(args.phase, sha, read_trials(args.ledger, strict=True))
        if reason:
            raise SystemExit(reason)
        if args.phase == "confirm" and not record_trial({**row, "verdict": "OPENED"}, path=args.ledger):
            raise SystemExit("the attempt could not be recorded, so the window stays closed")
        panel, start, end = load(args.phase, args.replay)
        if spec.get("events"):
            breadth.attach_events(panel, json.loads((args.replay / spec["events"]).read_text(encoding="utf-8")))
        if spec.get("filings"):
            breadth.attach_filings(panel, json.loads((args.replay / spec["filings"]).read_text(encoding="utf-8")))
        if spec.get("insiders"):
            breadth.attach_insiders(panel, json.loads((args.replay / spec["insiders"]).read_text(encoding="utf-8")))
        result = breadth.evaluate(panel, signal, start, end)
        bar = LEVEL / tried if args.phase == "dev" else LEVEL
        verdict = "PASS" if result["p_one_sided"] < bar else "NO"
        if not record_trial({**row, **result, "bar": bar, "verdict": verdict}, path=args.ledger):
            raise SystemExit("the result could not be recorded; it does not count")
    print(f"{row['name']} on {args.phase}: {result['annual_pct']:+.2f}%/yr per dollar held (s.e. {result['se_pct']:.2f}), "
          f"t {result['t']:.2f}, one-sided p {result['p_one_sided']:.4f} against {bar:.4f}: {verdict}. Halves "
          f"{result['first_half_pct']:+.2f} / {result['second_half_pct']:+.2f}; after 10 bps a dollar {result['net_annual_pct']:+.2f}; "
          f"{result['scored_share']:.0%} of members scored")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
