"""How large must an effect be to be seen, and is a synthetic world as noisy as the real thing? Never prints what the real scores earned.

    PYTHONPATH=src:tools python docs/evidence/rounds/world_error.py REPLAY

The worlds are those of `own_alpha.Table.steps`. Until 2026-12-31 they gave every company another's scores and had half the real noise;
commit 825d92d has that comparison.
"""

import multiprocessing
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

import own_alpha as learner
import rounds
from autopoiesis.research import alpha_loop, breadth, own_alpha
from autopoiesis.research.trials import read_trials

kept = rounds.Setting(**read_trials(rounds.LEDGER, strict=True)[-1]["setting"])
SIZES = [("nothing", 0), ("numbers", 4), ("numbers", 6), ("numbers", 8), ("numbers", 12), ("words", 4), ("words", 6), ("words", 8), ("words", 12)]
TABLES: list = []


def world(job: tuple[int | None, str, float]) -> tuple[float, float, bool]:
    seed, case, pct = job
    first = TABLES[0][0]
    planted, rng = np.zeros(len(first.signs)), np.random.default_rng((20261230, seed or 0))
    text = np.array([isinstance(s, dict) and s["terms"][0]["field"] in own_alpha.TEXTS for s in first.signals])
    basic = np.arange(len(text)) < first.basic
    if case == "numbers":
        planted[rng.choice(np.flatnonzero((first.signs == 0) & basic & ~text), 6, replace=False)] = pct / 100 / breadth.TOP_TENTH * rng.choice((-1.0, 1.0), 6)
    elif case == "words":
        planted[text & basic] = pct / 100 / breadth.TOP_TENTH
    net, known = [], None
    for table, judged in TABLES:
        got = table.run(rounds.WAY, table.steps(seed), judged, planted if pct else None, seed or 0, known)
        known = got["past"]
        net.append(got["net"])
    whole = alpha_loop.verdict(np.concatenate(net))
    return whole["annual_pct"], whole["se_pct"], learner.passes(whole)


if __name__ == "__main__":
    TABLES += rounds.Bench(Path(sys.argv[1]), {}, 24, Path("/dev/null")).tables(kept)
    print(f"the real portfolio: error {world((None, 'nothing', 0))[1]:.2f}", flush=True)
    with ProcessPoolExecutor(16, mp_context=multiprocessing.get_context("fork")) as pool:
        for case, pct in SIZES:
            got = np.array(list(pool.map(world, [(s, case, pct) for s in range(980_000, 980_096)])))
            print(f"SYNTHETIC {case} {pct}% a year: earns {got[:, 0].mean():+.2f}, error {got[:, 1].mean():.2f} ({got[:, 1].min():.2f} to {got[:, 1].max():.2f}), found {got[:, 2].mean():.0%}", flush=True)
