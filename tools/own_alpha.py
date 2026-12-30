"""Prove and test the portfolio that finds its own signals (`research/own_alpha.py`). No broker, no order.

    python tools/own_alpha.py prove --worlds 200 --first 2000   REAL returns with PLANTED (synthetic) effects
    python tools/own_alpha.py history --spec S                  the one registered look at 2018-01..2021-07

Four ways to run the same years are compared: all basic signals, learning on the published ones only, the published ones in
equal parts for ever, and the weights of the first way handed to signals drawn by chance.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_name, "1")

import numpy as np

import alpha_loop as tool
import signal_breadth
from autopoiesis.research import alpha_loop, breadth, explore, own_alpha, prereg
from autopoiesis.research.trials import read_trials, record_trial, trial_session

WAYS = ("all basic signals", "published ones, learning", "published ones, equal parts", "weights handed out by chance")
LEVEL = 0.025  # two tests share these years: l1 and this one
DEV_FILES = {"filings": "filings.json", "texts": "filing-texts.json", "insiders": "insiders.json"}
CASES = {"nothing works": (0.0, 0), "6 hidden signals earn 4%": (4.0, 6), "6 hidden signals earn 8%": (8.0, 6)}


class Table:
    """Every basic signal's score at every weekly reset, worked out once."""

    def __init__(self, panel: breadth.Panel, start: int, end: int, published: list[dict], workers: int, even_risk: bool = False, bps: float = 10,
                 also: tuple[str, ...] = (), most: float = 1.0, ideas: Any = (), factors: int = breadth.FACTORS,
                 even_signals: bool = False):
        global _TABLE
        self.even_risk, self.how, self.most, self.factors = even_risk, alpha_loop.Learner(cost=bps / 1e4), most, factors
        self.panel, self.start, self.end = panel, start, end
        self.signals, self.signs = own_alpha.every_signal(published, also)
        self.basic = len(self.signals)
        self.signals = [*self.signals, *map(explore.signal, ideas)]
        self.signs = np.append(self.signs, np.zeros(len(ideas)))
        self.even_signals = even_signals
        self.bases: dict[int, tuple[Any, Any]] = {}
        self.z: dict[int, Any] = {}
        _TABLE = self
        with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("fork")) as pool:
            for u, basis, z in pool.map(_scores, [t - breadth.DELAY for t in range(start, end, breadth.EVERY)], chunksize=2):
                self.bases[u], self.z[u] = basis, z
        # Companies in the order of when they were members, so that a swap is between two that are there at the same time.
        there = np.zeros((len(self.bases), len(panel.symbols)), bool)
        for i, (cols, _) in enumerate(self.bases.values()):
            there[i, cols] = True
        self.ever = np.flatnonzero(there.any(axis=0))
        weeks = np.arange(len(there))[:, None]
        middle = (weeks * there).sum(axis=0) / np.maximum(there.sum(axis=0), 1)
        self.ever = self.ever[np.lexsort((middle[self.ever], (there.sum(axis=0)[self.ever] * 10) // len(there)))]

    def steps(self, seed: int | None = None) -> list[alpha_loop.Step]:
        """The positions of every signal. With a seed each company has the scores of another, always the same one: SYNTHETIC."""
        many = len(self.panel.symbols)
        other, group = np.arange(many), np.zeros(many, int)
        if seed is not None:
            rng = np.random.default_rng(seed)
            for k, block in enumerate(np.array_split(self.ever, max(1, len(self.ever) // 50))):
                other[block], group[block] = rng.permutation(block), k

        def score(_panel: Any, u: int, cols: Any) -> Any:
            place = np.full(many, len(cols))
            place[cols] = np.arange(len(cols))
            z = np.vstack([self.z[u], np.zeros(self.z[u].shape[1])])[place[other[cols]]]
            if seed is not None:  # what the companies of a block have in common would still be true of them
                there, k = place[other[cols]] < len(cols), group[cols]
                sums = np.zeros((k.max() + 1, z.shape[1]))
                np.add.at(sums, k[there], z[there])
                z[there] -= (sums / np.maximum(np.bincount(k[there], minlength=len(sums)), 1)[:, None])[k[there]]
            return z
        return alpha_loop.positions(self.panel, score, self.start, self.end, self.bases, own_alpha.PACE, self.even_risk)

    def run(self, way: str, steps: list[alpha_loop.Step], judged: int, planted: Any = None, seed: int = 0, before: Any = None) -> dict[str, Any]:
        many = len(self.panel.symbols)
        if way in WAYS[1:3]:
            few = self.signs != 0
            told = self.signs[few]
            part = [alpha_loop.Step(s.t, s.stop, s.month, s.cols, s.weights[:, few] * told, s.scores[:, few] * told, s.returns[:, few] * told, s.traded[few])
                    for s in steps]
            if planted is not None:  # what the published ones earn from effects planted on others
                extra = [s.scores @ planted / 252 for s in steps]
                part = [alpha_loop.Step(p.t, p.stop, p.month, p.cols, p.weights, p.scores, p.returns + p.weights.T @ e, p.traded) for p, e in zip(part, extra, strict=True)]
            equal = (lambda past, traded, how: np.ones(past.shape[1])) if way == WAYS[2] else None
            return alpha_loop.combine(part, many, judged, self.how, believe=equal, before=before)
        believe = own_alpha.believer(self.signs, self.most, self.even_signals)
        if way == WAYS[3]:
            believe = own_alpha.by_chance(believe, np.random.default_rng((7, seed)), len(self.signs))
        return alpha_loop.combine(steps, many, judged, self.how, planted=planted, believe=believe, before=before)


_TABLE: Table


def _scores(u: int) -> tuple[int, tuple[Any, Any], Any]:
    panel = _TABLE.panel
    cols = breadth.eligible(panel, u)
    return u, (cols, breadth.exposures(panel, u, cols, _TABLE.factors)), alpha_loop.signal_scores(_TABLE.signals)(panel, u, cols).astype(np.float32)


def passes(got: dict[str, float], level: float = LEVEL) -> bool:
    return got["p_one_sided"] < level and got["first_half_pct"] > 0 and got["second_half_pct"] > 0


def _world(job: tuple[int, str]) -> dict[str, dict[str, float]]:
    """The four ways on one planted world. The effects sit on basic signals that were not published."""
    seed, case = job
    pct, count = CASES[case]
    rng = np.random.default_rng((20261229, seed))
    planted = np.zeros(len(_TABLE.signs))
    planted[rng.choice(np.flatnonzero(_TABLE.signs == 0), count, replace=False)] = pct / 100 / breadth.TOP_TENTH * rng.choice((-1.0, 1.0), count)
    steps = _TABLE.steps(seed)
    return {way: alpha_loop.verdict(_TABLE.run(way, steps, _TABLE.start + 250, planted if count else None, seed)["net"]) for way in WAYS}


def load(phase: str, replay: Path, names: dict[str, str], ranks: tuple[int, int]) -> tuple[breadth.Panel, int, int]:
    """Prices of one period for companies of these ranks, with what they and their insiders filed."""
    panel, start, end = signal_breadth.load(phase, replay, ranks=ranks)
    read = lambda name: json.loads((replay / names[name]).read_text(encoding="utf-8"))  # noqa: E731
    merged: dict[str, list] = {}
    for name in ("filings", "texts"):
        for ticker, rows in read(name).items():
            merged.setdefault(ticker, []).extend(rows)
    breadth.attach_filings(panel, tool.together(merged))
    breadth.attach_insiders(panel, read("insiders"))
    return panel, start, end


def prove(replay: Path, published: list[dict], first: int, worlds: int, workers: int, ranks: tuple[int, int], even_risk: bool, bps: float) -> None:
    panel, start, end = load("dev", replay, DEV_FILES, ranks)
    table = Table(panel, start, end, published, workers, even_risk, bps)
    scored = np.mean([np.mean((s.scores != 0).any(axis=1)) for s in table.steps(first)[::20]])
    print("REAL returns of 2021-08..2025-10, each company given another's scores so that nothing works; then PLANTED (synthetic) effects.")
    print(f"{len(table.signs)} basic signals, {int((table.signs != 0).sum())} published; {worlds} worlds a row from number {first}; judged after 250 sessions.")
    print(f"Companies {ranks[0] + 1} to {ranks[1]} by dollar volume, {bps:g} bps a dollar, {'even risk' if even_risk else 'equal dollars'}; {scored:.0%} of members have a score.")
    with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("fork")) as pool:
        done = list(pool.map(_world, [(i, case) for case in CASES for i in range(first, first + worlds)]))
    for k, case in enumerate(CASES):
        got = done[k * worlds:(k + 1) * worlds]
        print(f"\n{case}")
        whole = np.array([g[WAYS[0]]["annual_pct"] for g in got])
        for way in WAYS:
            x = np.array([g[way]["annual_pct"] for g in got])
            gap = whole - x
            print(f"  {way:29s} s.e. {np.mean([g[way]['se_pct'] for g in got]):.2f} {x.mean():+.2f}%/yr after cost; all basic signals are ahead by {gap.mean():+.2f} (s.e. {gap.std(ddof=1) / worlds ** 0.5:.2f}); "
                  f"passes the rule {np.mean([passes(g[way]) for g in got]):.1%}", flush=True)


def history(spec_path: Path, registry: Path | None, replay: Path, ledger: Path, workers: int) -> None:
    spec, sha, _ = prereg.load_verified_spec(spec_path, registry)
    row = {"name": spec_path.stem, "spec_sha256": sha, "family": spec["family"], "phase": "history"}
    with trial_session(ledger):
        if any(r.get("spec_sha256") == sha for r in read_trials(ledger, strict=True)):
            raise SystemExit("this spec was already opened; the window is not read twice")
        # l2 names none of these: it was the 500 largest, equal dollars, 10 bps.
        panel, start, end = load(spec.get("bars", "confirm"), replay, spec, tuple(json.loads(spec.get("ranks", f"[0, {breadth.TOP_N}]"))))
        published = [breadth.parse_signal(s) for s in json.loads(spec["signals"])]
        table = Table(panel, start, end, published, workers, spec.get("even_risk") == "yes", float(spec.get("bps", 10)))
        judged = next(i for i in range(start, end, breadth.EVERY) if panel.calendar[i] >= date.fromisoformat(spec["judged_from"]))
        level = float(spec.get("level", LEVEL))
        if not record_trial({**row, "verdict": "OPENED"}, path=ledger):
            raise SystemExit("the attempt could not be recorded, so the window stays closed")
        steps = table.steps()
        whole = table.run(WAYS[0], steps, judged)
        got = alpha_loop.verdict(whole["net"])
        verdict = "PASS" if passes(got, level) else "NO"
        if not record_trial({**row, **got, "bar": level, "verdict": verdict}, path=ledger):
            raise SystemExit("the result could not be recorded; it does not count")
    print(f"{row['name']}: {tool._line(got)}: {verdict}")
    print("For information, not tests:")
    for way in WAYS[1:]:
        runs = [table.run(way, steps, judged, seed=i)["net"] for i in range(20 if way == WAYS[3] else 1)]
        gap = alpha_loop.verdict(whole["net"] - np.mean(runs, axis=0))
        print(f"  {way:29s} {np.mean(runs) * 25200:+.2f}%/yr; all basic signals are ahead by {gap['annual_pct']:+.2f} (s.e. {gap['se_pct']:.2f}, p {gap['p_one_sided']:.3f})")
    names = [f"{s['terms'][0]['field']}/{s['terms'][0]['window']}" for s in table.signals]
    held = np.array([m / max(np.abs(m).sum(), 1e-12) for _, m in whole["weights"]])
    print(f"  signals held at once: {np.mean((np.abs(held) > 0).sum(axis=1)):.0f}; share that changed each month: {np.abs(np.diff(held, axis=0)).sum(axis=1).mean() / 2:.0%}")
    for label, m in (("first", held[0]), ("last", held[-1])):
        print(f"  {label} month: " + ", ".join(f"{names[i]} {m[i]:+.2f}" for i in np.argsort(-np.abs(m))[:10]))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("phase", choices=["prove", "history"])
    p.add_argument("--spec", type=Path)
    p.add_argument("--registry", type=Path, default=None)
    p.add_argument("--replay", type=Path, default=signal_breadth.REPLAY)
    p.add_argument("--ledger", type=Path, default=signal_breadth.LEDGER)
    p.add_argument("--first", type=int, default=2000)
    p.add_argument("--worlds", type=int, default=200)
    p.add_argument("--workers", type=int, default=24)
    p.add_argument("--ranks", type=int, nargs=2, default=(0, breadth.TOP_N))
    p.add_argument("--even-risk", action="store_true")
    p.add_argument("--bps", type=float, default=10)
    args = p.parse_args(argv)
    if args.phase == "history":
        if args.spec is None:
            p.error("--spec is required")
        history(args.spec, args.registry, args.replay, args.ledger, args.workers)
    else:
        spec = prereg.load_spec(ROOT / "docs/research/specs/l1-learned-alpha.spec")
        prove(args.replay, [breadth.parse_signal(s) for s in json.loads(spec["signals"])], args.first, args.worlds, args.workers, tuple(args.ranks), args.even_risk, args.bps)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
