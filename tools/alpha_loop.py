"""Calibrate and test the portfolio that learns which signals to trust (research only; no broker).

    python tools/alpha_loop.py calibrate                      planted effects on 2021-2025, no signal is read
    python tools/alpha_loop.py coverage --spec <spec>         share of members each signal can score, no return is read
    python tools/alpha_loop.py history  --spec <spec>         the one registered look at 2018-01..2021-07

`history` is refused unless the spec is byte-identical to its registration, and works once: the attempt goes
to the ledger before a return is read. The parts are then taken out one at a time, for information only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_name, "4")

import numpy as np

import signal_breadth
from autopoiesis.research import alpha_loop, breadth, prereg
from autopoiesis.research.trials import read_trials, record_trial, trial_session

LEVEL = 0.05
JUDGED_FROM = date(2018, 1, 2)
#: Planted yearly return of the top tenth, by share of the signals that carry it.
PLANTED = {"nothing works": (0.0, 1.0), "all earn 1%": (1.0, 1.0), "all earn 2%": (2.0, 1.0), "all earn 3%": (3.0, 1.0),
           "a third earn 5%": (5.0, 1 / 3), "a third earn 8%": (8.0, 1 / 3)}


def calibrate(replay: Path, count: int, paths: int, seed: int = 20261228) -> None:
    """REAL returns of 2021-2025, SYNTHETIC signals and effects: how often is the whole loop called a success?"""
    panel, start, end = signal_breadth.load("dev", replay)
    names, rng = len(panel.symbols), np.random.default_rng(seed)
    judged_from = start + 250
    ways = {"learning": alpha_loop.Learner(), "fixed": alpha_loop.Learner(learn=False)}
    passed = {(case, way): 0 for case in PLANTED for way in ways}
    earned = dict.fromkeys(passed, 0.0)
    no_cost = 0
    bases: dict = {}
    for _ in range(paths):
        steps = alpha_loop.positions(panel, alpha_loop.random_scores(rng, names, count), start, end, bases)
        order = rng.permutation(count)
        for case, (edge, share) in PLANTED.items():
            planted = np.where(order < round(share * count), edge / 100 / breadth.TOP_TENTH, 0.0)
            for way, how in ways.items():
                out = alpha_loop.combine(steps, names, judged_from, how, planted)
                got = alpha_loop.verdict(out["net"]) if out["net"].any() else None
                passed[case, way] += _passes(got)
                earned[case, way] += got["annual_pct"] if got else 0.0
                if case == "nothing works" and way == "learning" and out["gross"].any():
                    no_cost += breadth.judge(out["gross"])["p_one_sided"] < LEVEL
    print(f"REAL returns, SYNTHETIC signals and effects. {count} signals, {paths} paths, {(end - judged_from) / 252:.1f} years judged.")
    for case in PLANTED:
        print(f"{case:18s} " + "   ".join(f"{way}: passes {passed[case, way] / paths:4.0%}, earns {earned[case, way] / paths:+.2f}%/yr" for way in ways))
    print(f"nothing works, before cost, p < {LEVEL}: {no_cost / paths:.1%}")


def _passes(got: dict | None) -> bool:
    return bool(got) and got["p_one_sided"] < LEVEL and got["first_half_pct"] > 0 and got["second_half_pct"] > 0


def load(spec: dict, replay: Path) -> tuple[breadth.Panel, int, int, list[dict]]:
    panel, start, end = signal_breadth.load("confirm", replay)
    read = lambda name: json.loads((replay / spec[name]).read_text(encoding="utf-8"))  # noqa: E731
    merged: dict[str, list] = {}
    for name in ("filings", "texts"):
        for ticker, rows in read(name).items():
            merged.setdefault(ticker, []).extend(rows)
    breadth.attach_filings(panel, together(merged))
    breadth.attach_insiders(panel, read("insiders"))
    return panel, start, end, [breadth.parse_signal(s) for s in json.loads(spec["signals"])]


def together(filed: dict[str, list]) -> dict[str, list]:
    """One row a filing day, holding the figures and the text measure of that day's filing."""
    out = {}
    for ticker, rows in filed.items():
        days: dict[str, dict[str, float]] = {}
        for day, found in rows:
            days.setdefault(day, {}).update(found)
        out[ticker] = sorted(days.items())
    return out


def coverage(spec: dict, replay: Path) -> dict[str, float]:
    panel, start, end, signals = load(spec, replay)
    have, total = np.zeros(len(signals)), 0
    for t in range(start, end, breadth.EVERY):
        u = t - breadth.DELAY
        cols = breadth.eligible(panel, u)
        total += len(cols)
        have += [np.isfinite(breadth.FIELDS[s["terms"][0]["field"]][0](panel, u, s["terms"][0]["window"], cols)).sum() for s in signals]
    return {s["terms"][0]["field"]: float(h / total) for s, h in zip(signals, have, strict=True)}


def history(spec_path: Path, registry: Path | None, replay: Path, ledger: Path, draws: int = 200) -> None:
    spec, sha, _ = prereg.load_verified_spec(spec_path, registry)
    row = {"name": spec_path.stem, "spec_sha256": sha, "family": spec["family"], "phase": "history"}
    with trial_session(ledger):
        if any(r.get("spec_sha256") == sha for r in read_trials(ledger, strict=True)):
            raise SystemExit("this spec was already opened; the window is not read twice")
        panel, start, end, signals = load(spec, replay)
        judged_from = next(i for i, d in enumerate(panel.calendar) if d >= JUDGED_FROM)
        if start < breadth.LOOKBACK + breadth.DELAY:
            raise SystemExit("too little history before the first session; the window stays closed")
        if not record_trial({**row, "verdict": "OPENED"}, path=ledger):
            raise SystemExit("the attempt could not be recorded, so the window stays closed")
        names, bases = len(panel.symbols), {}
        steps = alpha_loop.positions(panel, alpha_loop.signal_scores(signals), start, end, bases)
        out = alpha_loop.combine(steps, names, judged_from)
        got = alpha_loop.verdict(out["net"])
        got["before_cost_pct"] = float(out["gross"].mean()) * 25200
        verdict = "PASS" if _passes(got) else "NO"
        labels = [s["terms"][0]["field"] for s in signals]
        weights = {panel.calendar[t].isoformat(): dict(zip(labels, np.round(m, 4).tolist(), strict=True)) for t, m in out["weights"]}
        if not record_trial({**row, **got, "bar": LEVEL, "verdict": verdict, "last_weights": weights[max(weights)]}, path=ledger):
            raise SystemExit("the result could not be recorded; it does not count")
    print(f"{row['name']}: {_line(got)}, before cost {got['before_cost_pct']:+.2f}: {verdict}")
    for day in sorted(weights)[::6]:
        print("  weights", day, {k: round(v, 2) for k, v in weights[day].items() if v > 0.005})
    groups = {"no learning": None, "no company accounts": {"cash_profit", "accruals", "profit_change"}, "no filing texts": {"text_same"},
              "no insiders": {"insider_net"}, "prices and volume only": {"cash_profit", "accruals", "profit_change", "text_same", "insider_net"}}
    print("For information, not tests:")
    for name, gone in groups.items():
        keep = [i for i, label in enumerate(labels) if not gone or label not in gone]
        less = [_only(s, keep) for s in steps]
        other = alpha_loop.combine(less, names, judged_from, alpha_loop.Learner(learn=gone is not None))["net"]
        gap = breadth.judge(out["net"] - other) if (out["net"] - other).any() else {"annual_pct": 0.0, "se_pct": 0.0}
        print(f"  {name:24s} {_line(alpha_loop.verdict(other)) if other.any() else 'holds nothing'}; the part adds {gap['annual_pct']:+.2f} (s.e. {gap['se_pct']:.2f})")
    for i, label in enumerate(labels):
        alone = breadth.judge(np.concatenate([s.returns[:, i] for s in steps if s.t >= judged_from]))
        cost = sum(s.traded[i] for s in steps if s.t >= judged_from) / (end - judged_from) * 25200 * breadth.COST
        print(f"  {label:22s} alone, before cost {alone['annual_pct']:+.2f} (s.e. {alone['se_pct']:.2f}), cost {cost:.2f}")
    rng = np.random.default_rng(20261228)
    luck = []
    for _ in range(draws):
        fake = alpha_loop.positions(panel, alpha_loop.random_scores(rng, names, len(signals)), start, end, bases)
        net = alpha_loop.combine(fake, names, judged_from)["net"]
        luck.append(float(net.mean()) * 25200)
    print(f"  random signals instead: mean {np.mean(luck):+.2f}, {np.mean(np.array(luck) >= got['annual_pct']):.1%} of {draws} do as well")


def _only(step: alpha_loop.Step, keep: list[int]) -> alpha_loop.Step:
    return alpha_loop.Step(step.t, step.stop, step.month, step.cols, step.weights[:, keep], step.scores[:, keep],
                           step.returns[:, keep], step.traded[keep])


def _line(got: dict[str, float]) -> str:
    return (f"{got['annual_pct']:+.2f}%/yr after cost (s.e. {got['se_pct']:.2f}), p {got['p_one_sided']:.4f}, "
            f"halves {got['first_half_pct']:+.2f} / {got['second_half_pct']:+.2f}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("phase", choices=["calibrate", "coverage", "history"])
    p.add_argument("--spec", type=Path)
    p.add_argument("--registry", type=Path, default=None)
    p.add_argument("--replay", type=Path, default=signal_breadth.REPLAY)
    p.add_argument("--ledger", type=Path, default=signal_breadth.LEDGER)
    p.add_argument("--signals", type=int, default=14, help="how many synthetic signals `calibrate` holds")
    p.add_argument("--paths", type=int, default=200)
    args = p.parse_args(argv)
    if args.phase == "calibrate":
        calibrate(args.replay, args.signals, args.paths)
        return 0
    if args.spec is None:
        p.error("--spec is required")
    if args.phase == "history":
        history(args.spec, args.registry, args.replay, args.ledger)
        return 0
    spec, _, _ = prereg.load_verified_spec(args.spec, args.registry)
    for name, share in coverage(spec, args.replay).items():
        print(f"{name:22s} {share:.1%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
