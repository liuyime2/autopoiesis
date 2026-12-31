"""Could a test tell if the language model's reading of releases earns anything? SYNTHETIC effects; what the true scores earned is not worked out.

    PYTHONPATH=src:tools python docs/evidence/rounds/read_power.py REPLAY

Every world has the real answers and positions with nothing in them that works (`loud.py`), and an effect planted. The scores are held alone, 500 largest companies, 2023-10 to 2025-10.
"""

import json
import multiprocessing
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

import loud  # noqa: F401 - worlds as noisy as the real thing
import numpy as np

import own_alpha as learner
import rounds
import text_model as texts
from autopoiesis.research import alpha_loop, breadth, releases, text_model

replay = Path(sys.argv[1])
ticker = {r["adsh"]: r["ticker"] for r in texts.listed(replay, "releases", 16)}
lines = [json.loads(x) for f in (replay / "sec-releases-read").glob("*.jsonl") for x in f.read_text(encoding="utf-8").splitlines()]
read = {r["adsh"]: r for r in lines if r["answer"] and ticker.get(r["adsh"])}
use = sorted((r["filed"], ticker[a], releases.score(r["answer"])) for a, r in read.items())
told = text_model.Filings([t for _, t, _ in use], [date.fromisoformat(d) for d, _, _ in use], np.zeros((len(use), 1)))
panel, start, end = learner.load("dev", replay, rounds.FILED["dev"], (0, 500))
for name, to in (("text_learned", "filings"), ("releases_learned", "releases")):
    text_model.attach(panel, *rounds._text_scores(replay, name), name, to)
text_model.attach(panel, told, np.array([s for _, _, s in use]), "releases_read", "releases")
first = next(i for i in range(start, end, breadth.EVERY) if panel.calendar[i] >= date(2023, 10, 1))
table = learner.Table(panel, first, end, rounds.published_signals(), 24, True, 20, also=("text_learned", "releases_learned", "releases_read"), factors=20)
(at,) = [i for i, s in enumerate(table.signals) if s["terms"][0]["field"] == "releases_read"]


def world(job: tuple[int, int]) -> tuple[float, float, bool]:
    seed, pct = job
    alone = [alpha_loop.Step(s.t, s.stop, s.month, s.cols, s.weights[:, [at]], s.scores[:, [at]], s.returns[:, [at]], s.traded[[at]]) for s in table.steps(seed)]
    got = alpha_loop.verdict(alpha_loop.combine(alone, len(panel.symbols), first, table.how, planted=np.array([pct / 100 / breadth.TOP_TENTH]),
                                                believe=lambda *_: np.ones(1))["net"])
    return got["annual_pct"], got["se_pct"], learner.passes(got, 0.05)


if __name__ == "__main__":
    scores = np.concatenate(list(table.z.values()))
    like = np.abs(np.corrcoef(scores.T)[at])
    print(f"{len(use)} releases, {end - first} sessions; {np.mean(np.abs(scores[:, at]) > 1e-6):.0%} of members have a score; most like another signal: {np.sort(like)[-2]:.2f}")
    with ProcessPoolExecutor(24, mp_context=multiprocessing.get_context("fork")) as pool:
        for pct in (0, 4, 8, 12):
            got = np.array(list(pool.map(world, [(900_000 + k, pct) for k in range(192)])))
            print(f"SYNTHETIC {pct}% a year planted: earns {got[:, 0].mean():+.2f} after cost, s.e. {got[:, 1].mean():.2f}, found {got[:, 2].mean():.0%}", flush=True)
