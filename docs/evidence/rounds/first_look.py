"""Where the lead over VTI in the first look came from. Real returns of the design years: counted as one more look, never proof.

Fixed on 2026-12-30 before it was run, knowing only the first look: +5.7% a year ahead of VTI (s.e. 3.1), +4.8 and +6.7 in the halves, while the
long and short portfolio of the same signals made +1.1% (s.e. 0.9).

1. Market risk. The account's daily return on VTI's: beta, and what is left a year.
2. Chance. 200 accounts that pick by a random view, with the same members, price rule, buffer, cost and daily stop. "wild": the random view is multiplied by
   volatility, as the real one is, so both lean to wild companies. "plain": it is not. A company keeps its random view for about a year.
   THE RULE: the signals choose better than chance only if what is left after market risk beats 95% of the "wild" accounts.
3. The price rule. A name must cost $500 or less. Adjusted prices were read, so one that split later may have come in too early. Again with the raw price
   (this part is gone from the file: `long_only.allowed` reads the raw price since).
4. By year, and without the ten names that paid most.

    PYTHONPATH=src:tools python docs/evidence/rounds/first_look.py REPLAY_DIR
"""
from __future__ import annotations

import multiprocessing
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

import rounds as r
from autopoiesis.research import breadth, long_only

HOW = r.Setting(even_risk=True, also=("text_learned", "releases_learned"), ranks=(0, 1500), bps=20, factors=20, memory=True)
KEEP = np.exp(-5 / 252)


def judged(table, held, line, rest, first):
    """Daily returns of the account and of VTI on the dollars invested."""
    book = long_only.follow(table.panel, held, table.end, long_only.Rule().pool, HOW.bps / 1e4, rest)
    line = line[book.first - first:]
    market = line[1:] / line[:-1] - 1
    work = book.invested > 0
    return np.where(work, book.pnl / np.maximum(book.invested, 1.0), market), market, book


def left(own, market):
    """Beta, what is left after it and its standard error in % a year, and the plain lead."""
    beta = np.cov(own, market)[0, 1] / market.var(ddof=1)
    got = breadth.judge(own - beta * market)
    return {"beta": float(beta), "alpha_pct": got["annual_pct"], "se_pct": got["se_pct"], "lead_pct": float((own - market).mean() * 25200), "vol_pct": float(own.std() * 252 ** 0.5 * 100)}


def by_chance(job):
    seed, kind = job
    out = []
    for (table, steps, first), line, rest in zip(PARTS, LINES, RESTS, strict=True):
        rng, held, plan = np.random.default_rng((seed, first)), {}, []
        view = rng.standard_normal(len(table.panel.symbols))
        for s in steps:
            view = KEEP * view + (1 - KEEP ** 2) ** 0.5 * rng.standard_normal(len(view))
            if s.t < first:
                continue
            u = s.t - breadth.DELAY
            wild = np.maximum(table.panel.returns[u - 63:u][:, s.cols].std(axis=0), 1e-4) if kind == "wild" else 1.0
            held = long_only.choose(table.panel, u, s.cols, view[s.cols] * wild, held, long_only.Rule())
            plan.append((s.t, held))
        own, market, book = judged(table, plan, line, rest, first)
        out.append((own, market, book.traded.sum() / long_only.Rule().pool / len(own) * 252))
    return left(np.concatenate([o for o, _, _ in out]), np.concatenate([m for _, m, _ in out])) | {"traded": float(np.mean([t for *_, t in out]))}


def report(name, parts):
    own, market = (np.concatenate([p[i] for p in parts]) for i in (0, 1))
    row = left(own, market) | {"traded": float(np.mean([p[2].traded.sum() / long_only.Rule().pool / len(p[0]) * 252 for p in parts]))}
    print(name, {k: round(v, 2) for k, v in row.items()}, flush=True)
    return row


if __name__ == "__main__":
    replay = Path(sys.argv[1])
    funds = r._funds(replay)
    vti = {b[0][:10]: b[4] for b in funds["VTI"]}
    tables = r.Bench(replay, {}, 24, Path("/dev/null")).tables(HOW)
    plans = [held for held, _ in r.plans(tables, HOW)]
    PARTS = [(t, t.steps(), first) for t, first in tables]
    LINES = [np.array([vti[d.isoformat()] for d in t.panel.calendar[first - 1:t.end]]) for t, first in tables]
    RESTS = [r._rest(funds, t.panel.calendar[held[0][0]:t.end]) for (t, _), held in zip(tables, plans, strict=True)]
    real = [judged(t, held, line, rest, first) for (t, first), held, line, rest in zip(tables, plans, LINES, RESTS, strict=True)]
    ours = report("the signals", real)
    for name, part in zip(("  2018-2021, 500 largest", "  2022-2025, 1500 largest"), real, strict=True):
        report(name, [part])
    with ProcessPoolExecutor(24, mp_context=multiprocessing.get_context("fork")) as pool:
        for kind in ("wild", "plain"):
            got = list(pool.map(by_chance, [(s, kind) for s in range(200)]))
            for k in got[0]:
                x = [g[k] for g in got]
                print(f"chance, {kind}: {k} {np.mean(x):.2f}, 5% {np.percentile(x, 5):.2f}, 95% {np.percentile(x, 95):.2f}; ours is above {np.mean(np.array(x) < ours[k]):.1%}", flush=True)
    for (t, _), held, (own, market, book) in zip(tables, plans, real, strict=True):
        years = np.array([d.year for d in t.panel.calendar[book.first:t.end]])
        print("by year, ahead of VTI", {int(y): round(float((own - market)[years == y].sum() * 100), 1) for y in np.unique(years)}, flush=True)
        paid = np.zeros(len(t.panel.symbols))
        for at, nxt, shares in zip([a for a, _ in held], [*(a for a, _ in held[1:]), t.end], book.shares, strict=True):
            for c, q in shares.items():
                paid[c] += q * (t.panel.filled[nxt - 1, c] - t.panel.filled[at - 1, c])
        top = np.argsort(-paid)[:10]
        print("  paid most", [(t.panel.symbols[c], round(paid[c])) for c in top], "all", round(paid.sum()), "dollars", flush=True)
