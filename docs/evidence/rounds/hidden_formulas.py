"""SYNTHETIC effects of 4% a year on 6 formulas drawn by chance, in the real returns of 2022-08 to 2025-10. Are they found with those formulas on the table,
without them, and with 6 wrong ones? What do 6 useless ones cost when the effects are on basic signals, and how often does something pass when nothing works?

    python docs/evidence/rounds/hidden_formulas.py REPLAY        reads no real return of a portfolio: see loud.py
"""
import dataclasses
import json
import multiprocessing
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path[:0] = ["src", "tools"]
import loud  # worlds as noisy as the real thing
import numpy as np

import own_alpha as learner
import rounds
from autopoiesis.research import alpha_loop, breadth, explore, own_alpha
from autopoiesis.research.formula import Formula

WORLDS, SIZE = 96, 4.0
CASES = {"effects on 6 formulas, those on the table": (True, "right"), "effects on 6 formulas, none on the table": (True, ""), "effects on 6 formulas, 6 wrong ones on the table": (True, "wrong"),
         "effects on 6 basic signals, no formula": (False, ""), "effects on 6 basic signals, 6 useless formulas": (False, "wrong"), "nothing works, 6 useless formulas": (None, "wrong")}


def world(job):
    seed, case = job
    on_formulas, table = CASES[case]
    n, rng = T.basic, np.random.default_rng((5, seed))
    planted, sizes = np.zeros(n + 12), rng.choice((-1.0, 1.0), 6) * SIZE / 100 / breadth.TOP_TENTH
    if on_formulas:
        planted[n:n + 6] = sizes
    elif on_formulas is False:
        planted[rng.choice(np.flatnonzero(T.signs[:n] == 0), 6, replace=False)] = sizes
    use = np.array([*range(n), *{"right": range(n, n + 6), "wrong": range(n + 6, n + 12), "": ()}[table]])
    part = [alpha_loop.Step(s.t, s.stop, s.month, s.cols, s.weights[:, use], s.scores[:, use], s.returns[:, use] + s.weights[:, use].T @ (s.scores @ planted / 252), s.traded[use])
            for s in T.steps(seed)]
    net = alpha_loop.combine(part, len(T.panel.symbols), JUDGED, T.how, believe=own_alpha.believer(T.signs[use], T.most, T.even_signals))["net"]
    got = alpha_loop.verdict(net)
    return got["annual_pct"], learner.passes(got)


if __name__ == "__main__":
    replay = Path(sys.argv[1])
    kept = rounds.Setting(**json.loads(rounds.LEDGER.read_text().splitlines()[-1])["setting"])
    some = explore.by_chance(np.random.default_rng(11), [Formula.read("score = rank(sum(ret, 63)) * rank(cash_flow / assets)")] * 60)  # 6 operations, more or less
    T, JUDGED = rounds.load("dev", replay, rounds.published_signals(), dataclasses.replace(kept, also=(), ideas=tuple(x.text for x in some)), 16)
    assert not explore.looks_ahead(T.panel, some, [T.start + 200, T.end - 3])
    passed = [i for i, x in enumerate(explore.screen(T.steps(), some, T.how.cost)) if x["fate"].startswith("passed")]
    print(len(passed), "of", len(some), "formulas drawn by chance pass the screen; the first 12 are used", flush=True)
    columns = np.array([*range(T.basic), *(T.basic + i for i in passed[:12])])
    T.z, T.signs = {u: z[:, columns] for u, z in T.z.items()}, T.signs[columns]
    loud._kept.clear()  # worked out with all 60 of them
    T.steps()
    with ProcessPoolExecutor(16, mp_context=multiprocessing.get_context("fork")) as pool:
        out = list(pool.map(world, [(s, c) for c in CASES for s in range(700_000, 700_000 + WORLDS)]))
    for i, case in enumerate(CASES):
        o = out[i * WORLDS:(i + 1) * WORLDS]
        print(f"{case} | found {100 * np.mean([b for _, b in o]):.0f}% | earns {np.mean([a for a, _ in o]):.2f}% a year, error {np.std([a for a, _ in o]) / WORLDS ** 0.5:.2f}", flush=True)
