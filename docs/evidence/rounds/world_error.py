"""Is a synthetic world as noisy as the real thing? Prints only standard errors, never what the real scores earned.

    PYTHONPATH=src:tools python docs/evidence/rounds/world_error.py REPLAY

In a world every company has another's scores. That takes away what real scores share with real returns, such as winners that move together,
so a world may be quieter than the test it stands for, and the share of effects found in it too high.
"""

import multiprocessing
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import loud
import numpy as np

import own_alpha as learner
import rounds
from autopoiesis.research import alpha_loop
from autopoiesis.research.trials import read_trials

kept = rounds.Setting(**read_trials(rounds.LEDGER, strict=True)[-1]["setting"])
TABLES: list = []


def errors(seed: int | None) -> tuple[list[float], float]:
    """The error of every signal held alone, before cost, and of the learned portfolio."""
    alone, whole, known = [], [], None
    for table, judged in TABLES:
        steps = table.steps(seed)
        got = table.run(rounds.WAY, steps, judged, None, seed or 0, known)
        known = got["past"]
        whole.append(got["net"])
        alone.append(np.concatenate([s.returns for s in steps if s.t >= judged]))
    alone = np.concatenate(alone)
    return [alpha_loop.verdict(x)["se_pct"] for x in alone.T], alpha_loop.verdict(np.concatenate(whole))["se_pct"]


def spread(name: str, seeds: range) -> list[tuple[list[float], float]]:
    with ProcessPoolExecutor(12, mp_context=multiprocessing.get_context("fork")) as pool:
        got = list(pool.map(errors, seeds))
    whole = [w for _, w in got]
    print(f"learned portfolio, {len(seeds)} {name} worlds: error {np.mean(whole):.2f} ({min(whole):.2f} to {max(whole):.2f})", flush=True)
    return got


if __name__ == "__main__":
    bench = rounds.Bench(Path(sys.argv[1]), {}, 24, Path("/dev/null"))
    TABLES += bench.tables(kept)
    for table, _ in TABLES:
        table.steps()  # worked out once, before the others start
    real = errors(None)
    print(f"learned portfolio, real: error {real[1]:.2f}", flush=True)
    spread("loud", range(990_000, 990_096))
    learner.Table.steps = loud._real
    quiet = spread("quiet", range(990_000, 990_024))
    ratio = np.array(real[0]) / np.mean([w[0] for w in quiet], axis=0)
    names = [f"{s['terms'][0]['field']}/{s['terms'][0]['window']}" for s in TABLES[0][0].signals]
    print(f"signals alone: real error over that in a quiet world, median {np.median(ratio):.2f}, a quarter above {np.quantile(ratio, .75):.2f}, most {ratio.max():.2f}")
    print("  " + ", ".join(f"{names[i]} {ratio[i]:.2f}" for i in [*np.argsort(-ratio)[:4], *[names.index(n) for n in names if "learned" in n]]))
