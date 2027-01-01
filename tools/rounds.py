"""Small rounds that follow each other by themselves until every goal holds. No broker, no order; nothing here deploys.

    python tools/rounds.py run                 go on from the last round until all goals hold, or a new idea is needed
    python tools/rounds.py show                the goals against the setting that is kept
    python tools/rounds.py one --set '{...}'   measure one setting and record nothing
    python tools/rounds.py funds               download the prices of the funds the account holds
    python tools/rounds.py signal --spec S     look once at one registered signal held by itself; with --trial-worlds N only SYNTHETIC effects

A round takes the goal that is furthest away, tries one change from `docs/research/changes.json` and measures the whole chain: real
prices and filings, scores, learned weights, targets file, the real daemon against a simulated broker, account. The change is kept
when it helps a missing goal it is listed for on two sets of worlds that no earlier round used, and harms no other goal. When a round ends the next one
starts (`decide`). When the list is used up the loop explores by docs/research/METHOD.md: a language model writes formulas with
reasons, chance writes as many, both pass the same screen, and one look says whether the written ones earn more than before and than chance. The program ends, which wakes whoever started it, when every goal holds (0), a new idea is needed (3) or it failed twice (4).

What may be read. Planted effects are SYNTHETIC and free. Of the real portfolio only the size of the error is shown. Its return in the
design years is read when all else holds, at most `looks_at_design_years` times, and is never proof. Companies 501 and below
in 2018-2021 and everything after 2025-10 are refused here (`open_years`).
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import itertools
import json
import multiprocessing
import os
import shutil
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_name, "1")

import numpy as np
import requests

import own_alpha as learner
import rehearse
import signal_breadth
import text_model as texts
from autopoiesis.atomicio import write_json_atomic
from autopoiesis.basket import BAND
from autopoiesis.research import (
    alpha_loop,
    breadth,
    explore,
    formula,
    long_only,
    own_alpha,
    prereg,
    text_model,
)
from autopoiesis.research.trials import read_trials, record_trial, trial_session

GOALS, CHANGES = ROOT / "docs/research/goals.json", ROOT / "docs/research/changes.json"
LEDGER = ROOT / "docs/evidence/rounds/rounds.jsonl"
FACTS = ROOT / "docs/evidence/rounds/checked.json"   # what was counted by hand or by another program
LAST_DAY = date(2025, 10, 31)
FUNDS = ("SPY", "TLT", "BIL", "SGOV", "VTI", "ITOT")
WORLDS, WEEKS, FIRST_SEED = 48, 26, 100_000
#: The daemon without the single-symbol rules. On the real sessions of 2026-12-28 and 29 it sent the same orders without them for a fifth
#: and an eighth of the work (docs/research/SYSTEM_REVIEW_2026-12-24.md, section 15).
LEAN = {"AUTOPOIESIS_SYMBOLS": "SPY,BIL,TLT", "AUTOPOIESIS_ALLOWLIST": "SPY,BIL,TLT"}
#: Dollars of TLT the account holds and no rule trades. Not its 249 shares: at the prices of other years they, the SPY pool and the basket pass the
#: $71,000 limit, and a stock is not bought. At today's price they come within about $1,200 of it.
BONDS = 19_800
SLEEVE = 19_000
LOOK_WORLDS = 384   # synthetic worlds in which a registered signal has to be found before it is looked at
MOST_IDEAS = 6   # of its own ideas the loop may add in one round
ASKS = 4         # times the model is asked in one round, until it has written a full batch the language allows
BY_HAND = 3      # looks at the design years outside the loop since the first round, docs/evidence/rounds/README.md
LOOKED = ("alpha_pct", "alpha_se", "alpha_first_pct", "alpha_second_pct", "beta", "annual_pct", "se_pct", "p_one_sided", "first_half_pct", "second_half_pct", "long_short_pct", "long_short_se")
PERIODS = ("confirm", "dev")   # 2018-01 to 2021-07, then 2022-08 to 2025-10
#: Goes up when the same goals are measured, or a change is judged, in another way. The kept setting is then measured afresh and changes may be tried again.
MEASURE = 5
CASES = ("nothing", "signals", "texts")
WAY, FIXED = learner.WAYS[0], learner.WAYS[1]
FILED = {"dev": {"filings": "filings-v3.json", "texts": "filing-texts-v2.json", "insiders": "insiders.json"},
         "confirm": {"filings": "filings-2016-v3.json", "texts": "filing-texts-2016-v2.json", "insiders": "insiders-2016.json"}}
WORDS = {"text_learned": "filing-changes-v2.npz", "releases_learned": "release-changes-v2.npz"}   # the releases have the smaller companies too


@dataclasses.dataclass(frozen=True)
class Setting:
    """Everything a change may switch. Limits, the pool and what may be bought are not here."""

    ranks: tuple[int, int] = (0, breadth.TOP_N)
    even_risk: bool = False
    bps: float = 10
    most: float = 1.0
    also: tuple[str, ...] = ()
    way: str = "top"
    factors: int = breadth.FACTORS         # sources of common risk taken out besides the market
    even_signals: bool = False             # the learner weighs signals at the same risk, so that quiet ones are not held down most
    memory: bool = False                   # in 2022 the learner still knows what it saw until 2021
    ideas: tuple[str, ...] = ()            # formulas the model wrote and the loop kept

    def __post_init__(self) -> None:
        for name in ("ranks", "also"):
            object.__setattr__(self, name, tuple(getattr(self, name)))
        object.__setattr__(self, "ideas", tuple(formula.Formula.read(x).text for x in self.ideas))
        if not set(self.also) <= set(own_alpha.EXTRA) or self.way not in ("top", "matched") or not 0 < self.most <= 1 or self.bps < 10 or not breadth.FACTORS <= self.factors <= 40:
            raise ValueError(f"not a setting this loop may use: {self}")


# --- what may be read -----------------------------------------------------------------------------


def open_years(phase: str, ranks: tuple[int, int]) -> None:
    """Refuse the years and companies that are kept for the full test and the exam."""
    if phase not in FILED:
        raise PermissionError(f"{phase!r} is not a period of the design years")
    if phase == "confirm" and ranks[1] > breadth.TOP_N:
        raise PermissionError("companies 501 and below in 2018-2021 are kept for the full test")


def load(phase: str, replay: Path, published: list[dict], how: Setting, workers: int) -> tuple[learner.Table, int]:
    """Every signal's score at every reset of one period, and the first session that is judged."""
    ranks = how.ranks if phase == "dev" else (0, breadth.TOP_N)
    open_years(phase, ranks)
    panel, start, end = learner.load(phase, replay, FILED[phase], ranks)
    if panel.calendar[-1] > LAST_DAY:
        raise PermissionError(f"the prices go on to {panel.calendar[-1]}, after the design years")
    if "holders_change" in how.also:
        rows = json.loads((replay / "managers.json").read_text(encoding="utf-8"))
        breadth.attach_filings(panel, {t: [(day, {"holders_change": x}) for day, x, _ in r if day <= LAST_DAY.isoformat()] for t, r in rows.items()}, "holdings")
    if set(how.also) & set(own_alpha.PUBLIC):
        breadth.attach_public(panel, json.loads((replay / "public.json").read_text(encoding="utf-8")), LAST_DAY.isoformat())
    for name in (x for x in how.also if x in own_alpha.TEXTS):
        told, score = _text_scores(replay, name)
        text_model.attach(panel, told, score, name, "filings" if name == "text_learned" else "releases")
    table = learner.Table(panel, start, end, published, workers, how.even_risk, how.bps, how.also, how.most,
                          [formula.Formula.read(x) for x in how.ideas], how.factors, how.even_signals)
    judged = start + 250 if phase == "dev" else next(i for i in range(start, end, breadth.EVERY) if panel.calendar[i] >= texts.JUDGED_FROM)
    return table, judged


def _text_scores(replay: Path, name: str) -> tuple[text_model.Filings, Any]:
    """Scores of words learned quarter by quarter from earlier outcomes in the 500 largest, kept on disk for these words and these prices."""
    if name == "releases_read":
        raise NotImplementedError("the language model's answers are not joined yet")
    table = WORDS[name]
    prices = b"".join((replay / signal_breadth.PHASES[p][0] / "manifest.json").read_bytes() for p in PERIODS)
    digest = hashlib.sha256((replay / table).read_bytes() + prices).hexdigest()[:12]
    kept = replay / f"rounds-{name}-{digest}.npy"
    told, windows = texts.load(replay, table)
    if not kept.exists():
        for panel, _, _ in windows:
            if panel.calendar[-1] > LAST_DAY:
                raise PermissionError("prices after the design years")
        score, _ = text_model.walk(told, [text_model.outcomes(p, told, a, b, {}) for p, a, b in windows])
        part = kept.with_suffix(".part")
        with part.open("wb") as f:
            np.save(f, score)
        part.chmod(0o600)
        part.replace(kept)
    return told, np.load(kept)


# --- one measurement ------------------------------------------------------------------------------


def _world(job: tuple[int, str]) -> tuple[float, bool, float, float, float, float]:
    """What the learner earns in one world, if it passes, what learning on the published signals only earns, what reaches the account,
    the earnings in standard errors, which do not grow with the size of the position, and that error."""
    seed, case = job
    tables, how = _MEASURED
    table = tables[0][0]
    rng = np.random.default_rng((20261230, seed))
    planted = np.zeros(len(table.signs))
    text = np.array([isinstance(s, dict) and s["terms"][0]["field"] in own_alpha.TEXTS for s in table.signals])  # the others are formulas
    basic = np.arange(len(text)) < table.basic
    if case == "signals":  # on signals every setting has, so that two settings meet the same worlds
        planted[rng.choice(np.flatnonzero((table.signs == 0) & basic & ~text), 6, replace=False)] = 4 / 100 / breadth.TOP_TENTH * rng.choice((-1.0, 1.0), 6)
    elif case == "texts":
        planted[text & basic] = 4 / 100 / breadth.TOP_TENTH
    whole, fixed, reaches, known = [], [], [], {WAY: None, FIXED: None}
    for table, judged in tables:
        steps = table.steps(seed)
        got = {way: table.run(way, steps, judged, planted if case != "nothing" else None, seed, known[way]) for way in known}
        if how.memory:
            known = {way: g["past"] for way, g in got.items()}
        whole.append(got[WAY]["net"])
        fixed.append(got[FIXED]["net"])
        reaches.append(_reaches(table, steps, judged, got[WAY]["weights"], planted, how) if case == "signals" else 0.0)
    days = [len(x) for x in whole]
    got = alpha_loop.verdict(np.concatenate(whole))
    return got["annual_pct"], learner.passes(got), alpha_loop.verdict(np.concatenate(fixed))["annual_pct"], float(np.average(reaches, weights=days)), got["annual_pct"] / got["se_pct"], got["se_pct"]


Tables = list[tuple[learner.Table, int]]   # 2018-01 to 2021-07 and 2022-08 to 2025-10, each with the first session that is judged
_MEASURED: tuple[Tables, Setting]


def _reaches(table: learner.Table, steps: list[alpha_loop.Step], judged: int, weights: list, planted: Any, how: Setting) -> float:
    """What the planted effect pays the long-only account above the average member, after cost, % a year. Real returns are not in it."""
    held: dict[int, float] = {}
    paid, cost, count = 0.0, 0.0, 0
    for s, now in held_after(table, steps, judged, weights, how):
        extra = s.scores @ planted
        at = {int(c): i for i, c in enumerate(s.cols)}
        paid += sum(w * extra[at[c]] for c, w in now.items()) / max(sum(now.values()), 1e-9) - float(extra.mean()) if now else 0.0
        cost += sum(abs(now.get(c, 0.0) - held.get(c, 0.0)) for c in {*now, *held}) * table.how.cost
        held, count = now, count + 1
    return (paid / count - cost / count * 252 / breadth.EVERY) * 100


def worlds(tables: Tables, how: Setting, block: int, workers: int) -> dict[str, Any]:
    """Over the same years as the look and the full test: an instrument judged on fewer years than the test looks weaker than it is."""
    global _MEASURED
    _MEASURED = tables, how
    cases = CASES if how.also else CASES[:2]
    seeds = range(FIRST_SEED + block * WORLDS, FIRST_SEED + (block + 1) * WORLDS)
    with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("fork")) as pool:
        done = list(pool.map(_world, [(s, c) for c in cases for s in seeds]))
    got = {c: done[i * WORLDS:(i + 1) * WORLDS] for i, c in enumerate(cases)}
    lead = np.array([a - b for a, _, b, *_ in got["signals"]])
    out = {"false_passes": float(np.mean([p for _, p, *_ in got["nothing"]])), "found": float(np.mean([p for _, p, *_ in got["signals"]])),
           "sure": [round(t, 3) for *_, t, _ in got["signals"]], "lead_t": float(lead.mean() / (lead.std(ddof=1) / len(lead) ** 0.5)),
           "reaches_account_pct": float(np.mean([r for *_, r, _, _ in got["signals"]])), "reached": [round(r, 3) for *_, r, _, _ in got["signals"]],
           "world_errors": [round(e, 3) for *_, e in done]}
    if "texts" in got:
        out |= {"found_text": float(np.mean([p for _, p, *_ in got["texts"]])), "sure_text": [round(t, 3) for *_, t, _ in got["texts"]]}
    return out


def held_after(table: learner.Table, steps: list[alpha_loop.Step], judged: int, weights: list, how: Setting):
    """What the long-only account holds after each reset, from the learned weights on the signals."""
    rule, held, mix, months = long_only.Rule(way=how.way), {}, None, dict(weights)
    for s in steps:
        mix = months.get(s.t, mix)
        if s.t < judged or mix is None:
            continue
        u = s.t - breadth.DELAY
        view = s.weights @ mix * np.maximum(table.panel.returns[u - 63:u][:, s.cols].std(axis=0), 1e-4)
        held = long_only.choose(table.panel, u, s.cols, view, held, rule)
        yield s, held


def plans(tables: Tables, how: Setting) -> list[tuple[list[tuple[int, dict[int, float]]], dict[str, Any]]]:
    """For each period the holdings after each reset, and the long and short result they come from."""
    out: list[tuple[list[tuple[int, dict[int, float]]], dict[str, Any]]] = []
    for table, judged in tables:
        steps = table.steps()
        whole = table.run(WAY, steps, judged, before=out[-1][1]["past"] if how.memory and out else None)
        out.append(([(s.t, held) for s, held in held_after(table, steps, judged, whole["weights"], how)], whole))
    return out


def fetch_funds(replay: Path) -> None:
    """Real daily bars of the funds the account holds, from before the first design year to the last day of them, on the consolidated tape."""
    from fetch_replay_bars import client_from_env

    client, bars = client_from_env(), {}
    for s in FUNDS:
        frame = client.get_bars(s, "1Day", "2017-12-01", LAST_DAY.isoformat(), adjustment="all", feed="sip").df
        bars[s] = [[i.isoformat(), *(float(row[k]) for k in ("open", "high", "low", "close", "volume"))] for i, row in frame.iterrows()]
        print(s, len(bars[s]), bars[s][0][0][:10], bars[s][-1][0][:10])
    write_json_atomic(replay / "design-funds.json", bars)


def _funds(replay: Path) -> dict[str, list[list[Any]]]:
    bars = json.loads((replay / "design-funds.json").read_text(encoding="utf-8"))
    return {s: [b for b in bars[s] if b[0][:10] <= LAST_DAY.isoformat()] for s in FUNDS}


def _rest(funds: dict[str, list[list[Any]]], days: list[date]) -> Any:
    """Dollars TLT and the SPY sleeve gain from the close before each session to its open. The sleeve is taken at its size of 2025-09."""
    out = np.zeros(len(days))
    for symbol, dollars in (("TLT", BONDS), ("SPY", SLEEVE)):
        gap = {b[0][:10]: b[1] / a[4] - 1 for a, b in itertools.pairwise(funds[symbol])}
        out += [dollars * gap[d.isoformat()] for d in days]
    return out


def _weeks(job: tuple[Any, ...]) -> tuple[list[dict[str, float]], list[tuple], list[str], int]:
    """Some weeks through the real daemon, beginning with what the research calculation held the week before."""
    panel, part, begin, funds, runtime, settings, bps, first, before = job
    column, days = {s: i for i, s in enumerate(panel.symbols)}, {d: i for i, d in enumerate(panel.calendar)}
    rows = {s: {b[0][:10]: i for i, b in enumerate(v)} for s, v in funds.items()}

    def bar(symbol: str, day: date) -> tuple[float, float, float]:
        if symbol in funds:
            i = rows[symbol][day.isoformat()]
            return funds[symbol][i - 1][4], funds[symbol][i][1], funds[symbol][i][4]
        c, i = column[symbol], days[day]
        before, opened = float(panel.filled[i - 1, c]), float(panel.open[i, c])
        return before, opened if opened == opened else before, float(panel.filled[i, c])

    folder = rehearse.workspace(runtime, history=False)
    shutil.rmtree(folder / "strategies")
    (folder / "strategies").mkdir()
    try:
        with rehearse.simulated():
            env = (settings or rehearse.pretend(folder)[1]) | LEAN
            got = rehearse.history([(panel.calendar[t], {panel.symbols[c]: w for c, w in held.items()}) for t, held in part], bar, funds, panel.calendar,
                                   folder, env, 75_000.0, {"TLT": float(BONDS // bar("TLT", panel.calendar[part[0][0]])[0]), **{panel.symbols[c]: float(q) for c, q in begin.items()}}, bps / 1e4,
                                   whole_days=1 if first else 0,
                                   before=before and (panel.calendar[before[0]], [panel.symbols[c] for c in before[1]]),
                                   gone=lambda s, day: s in column and not panel.has[days[day]:, column[s]].any())
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    ours = lambda s: s not in funds  # noqa: E731
    return [{s: q for s, q in h.items() if ours(s)} for h in got.held], [f for f in got.fills if ours(f[1])], got.found, got.rounds


def chain(panel: breadth.Panel, held: list[tuple[int, dict[int, float]]], how: Setting, funds: dict[str, list[list[Any]]], runtime: Path,
          settings: dict[str, str], pieces: int = 6) -> dict[str, Any]:
    """The last `WEEKS` weeks twice: by the research calculation and by the real daemon."""
    held = held[-WEEKS:]
    pool = long_only.Rule().pool
    first, end = held[0][0], held[-1][0] + 1
    book = long_only.follow(panel, held, end, pool, how.bps / 1e4, _rest(funds, panel.calendar[first:end]))
    cuts = [int(x) for x in np.linspace(0, len(held), pieces + 1)]
    jobs = []
    for a, b in itertools.pairwise(cuts):
        jobs.append((panel, held[a:b], book.shares[a - 1] if a else {}, funds, runtime, settings, how.bps, a == 0 and len(held) > 5, held[a - 1] if a else None))
    with ProcessPoolExecutor(pieces, mp_context=multiprocessing.get_context("spawn")) as workers:
        done = list(workers.map(_weeks, jobs))
    real = [h for got, _, _, _ in done for h in got]
    column = {s: i for i, s in enumerate(panel.symbols)}
    wanted = [{panel.symbols[c]: q for c, q in h.items()} for h in book.shares]
    # The live rule leaves a name alone inside its band, and after a stop of a day it trades at another price. So the daemon is right when it
    # holds the same names, each no further from its target than the band and the rounding to a whole share.
    checks = []
    for (t, weights), r, w in zip(held, real, wanted, strict=True):
        total = sum(weights.values())
        for s in sorted({*r, *w}):
            c, one = column[s], float(panel.filled[t, column[s]])
            budget = pool * weights.get(c, 0.0) / total
            fine = (r.get(s, 0) > 0) == (w.get(s, 0) > 0) and (r.get(s, 0) == w.get(s, 0) or abs(r.get(s, 0) * one - budget) <= BAND * budget + one)
            checks.append((fine, f"{panel.calendar[t]} {s}: {r.get(s, 0):g} and {w.get(s, 0):g}"))
    fills = [f for _, got, _, _ in done for f in got]
    # Each piece began with what the calculation held, so each is valued by itself, up to the start of the next.
    worth = lambda t, h: sum(q * float(panel.filled[t, column[s]]) for s, q in h.items())  # noqa: E731
    daemon = 0.0
    for (a, b), (held_by, got, _, _) in zip(itertools.pairwise(cuts), done, strict=True):
        end = held[b][0] - 1 if b < len(held) else held[-1][0]
        daemon += sum((1 if side == "sell" else -1) * q * p for _, _, side, q, p in got) + worth(end, held_by[-1])
        daemon -= worth(held[a][0] - 1, wanted[a - 1]) if a else 0.0
    years = len(book.pnl) / 252
    found = [x for _, _, wrong, _ in done for x in wrong]
    return {"same_holdings": float(np.mean([ok for ok, _ in checks])), "result_gap_pct": abs(daemon - float(book.pnl.sum())) / pool / years * 100, "daemon_problems": len(found),
            "examples": found[:5], "weeks": len(held), "daemon_rounds": sum(n for _, _, _, n in done), "daemon_fills": len(fills),
            "different": [what for ok, what in checks if not ok][:8]}


def look(replay: Path, published: list[dict], how: Setting, workers: int, tables: Tables, ledger: Path,
         chance: Setting | None = None) -> dict[str, Any]:
    """The real result of the design years. Counted and written down before it is read; a way to choose, never proof.

    With `chance`, the same setting with ideas drawn by chance, the same look also says by how many standard errors the proposed ones are ahead.
    """
    funds = _funds(replay)
    vti = {b[0][:10]: b[4] for b in funds["VTI"]}
    lines = [np.array([vti[d.isoformat()] for d in table.panel.calendar[judged - 1:table.end]]) for table, judged in tables]  # fails before the look is spent
    row = {"name": "design-look", "phase": "design", "setting": dataclasses.asdict(how)}
    if not record_trial({**row, "verdict": "OPENED"}, path=ledger):
        raise RuntimeError("the look could not be recorded, so it is not taken")
    apart, own, both, ahead, shares, betas = [], [], [], [], [], []
    by_chance = plans([load(phase, replay, published, chance, workers) for phase in PERIODS], chance) if chance else []
    for i, ((table, judged), (held, whole)) in enumerate(zip(tables, plans(tables, how), strict=True)):
        book = long_only.follow(table.panel, held, table.end, long_only.Rule().pool, how.bps / 1e4, _rest(funds, table.panel.calendar[held[0][0]:table.end]))
        close = lines[i][book.first - judged:]
        market = close[1:] / close[:-1] - 1
        apart.append(long_only.ahead(book, market))
        rest, beta = long_only.beyond(book, market)
        own.append(rest)
        betas.append(beta)
        both.append(whole["net"])
        if how.ideas:
            mix = np.abs([m for _, m in whole["weights"]])
            shares.append((mix / np.maximum(mix.sum(axis=1), 1e-12)[:, None])[:, table.basic:])
        if chance:
            ahead.append(whole["net"] - by_chance[i][1]["net"])
    got, wide = alpha_loop.verdict(np.concatenate(apart)), alpha_loop.verdict(np.concatenate(both))
    out = {k: got[k] for k in ("annual_pct", "se_pct", "p_one_sided", "first_half_pct", "second_half_pct")}
    alpha = alpha_loop.verdict(np.concatenate(own))  # the lead without what more market risk paid
    out |= {"beta": float(np.average(betas, weights=[len(x) for x in own])), "alpha_pct": alpha["annual_pct"], "alpha_se": alpha["se_pct"],
            "alpha_first_pct": alpha["first_half_pct"], "alpha_second_pct": alpha["second_half_pct"]}
    out |= {"long_short_pct": wide["annual_pct"], "long_short_se": wide["se_pct"]}
    if chance:
        lead = alpha_loop.verdict(np.concatenate(ahead))
        out["proposer_t"] = lead["annual_pct"] / max(lead["se_pct"], 1e-9)
    record_trial({**row, **out, "verdict": "DESIGN"}, path=ledger)
    return out | ({"shares": [round(float(x), 4) for x in np.concatenate(shares).mean(axis=0)]} if shares else {})


_ALONE: list[tuple[learner.Table, int, list[int], Any]]   # each period's table, the first session judged, the signals' columns and their signs


def _alone(job: tuple[int | None, float]) -> dict[str, float]:
    """The registered signals, each with the same weight, held by themselves in both periods. With a seed nothing works but an effect that is planted: SYNTHETIC."""
    seed, pct = job
    net = []
    for table, judged, at, sign in _ALONE:
        steps = [alpha_loop.Step(s.t, s.stop, s.month, s.cols, sign * s.weights[:, at], sign * s.scores[:, at], sign * s.returns[:, at], s.traded[at])
                 for s in table.steps(seed)]
        net.append(alpha_loop.combine(steps, len(table.panel.symbols), judged, table.how, believe=lambda *_: np.ones(len(at)),  # noqa: B023
                                      planted=None if seed is None else np.full(len(at), pct / 100 / breadth.TOP_TENTH))["net"])
    return alpha_loop.verdict(np.concatenate(net))


def signal(replay: Path, spec_path: Path, registry: Path | None, workers: int, ledger: Path, trial_worlds: int = 0) -> int:
    """Judge one registered signal, or several with equal weights as one, on the design years, once. With `trial_worlds` only SYNTHETIC effects are read, as often as wanted.

    A test that would miss most effects is no reason to spend a look, so the planted ones have to be found first."""
    global _ALONE
    if trial_worlds:
        spec, sha = prereg.load_spec(spec_path), ""
    else:
        spec, sha, _ = prereg.load_verified_spec(spec_path, registry)
        if any(r.get("spec_sha256") == sha for r in read_trials(ledger, strict=True)):
            raise SystemExit("this spec was looked at already; it is not looked at twice")
    terms = json.loads(spec["signal"])["terms"]
    how = Setting(**json.loads(spec["setting"]))
    _ALONE = []
    for phase in PERIODS:
        table, judged = load(phase, replay, published_signals(), how, workers)
        judged = max(judged, next(i for i in range(table.start, table.end, breadth.EVERY) if table.panel.calendar[i] >= date.fromisoformat(spec["judged_from"])))
        at = [next(i for i, s in enumerate(table.signals) if s["terms"][0]["field"] == t["field"]) for t in terms]
        scores = np.concatenate([z for u, z in table.z.items() if u >= judged])
        with np.errstate(invalid="ignore"):
            like = np.nan_to_num(np.abs(np.corrcoef(scores.T)))
        for i in at:
            near = int(np.argsort(-like[i])[1])
            print(f"{phase}: {table.signals[i]['terms'][0]['field']}: {np.mean(np.abs(scores[:, i]) > 1e-6):.1%} of members have a score; "
                  f"most like {table.signals[near]['terms'][0]}: {like[i][near]:.2f}", flush=True)
        _ALONE.append((table, judged, at, np.array([float(t["sign"]) for t in terms])))
    worlds, passed = trial_worlds or LOOK_WORLDS, []
    with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("fork")) as pool:
        for pct, count in ((0.0, min(worlds, 96)), (4.0, worlds)):
            got = list(pool.map(_alone, [(FIRST_SEED * 9 + i, pct) for i in range(count)]))
            passed.append(float(np.mean([learner.passes(g, float(spec["level"])) for g in got])))
            print(f"SYNTHETIC {pct:g}% a year planted, {count} worlds: earns {np.mean([g['annual_pct'] for g in got]):+.2f} after cost, "
                  f"s.e. {np.mean([g['se_pct'] for g in got]):.2f}, passes {passed[-1]:.1%}", flush=True)
    if trial_worlds:
        return 0
    bars = {g["metric"]: g["bar"] for g in json.loads(GOALS.read_text(encoding="utf-8"))["small"]}
    if passed[0] > bars["false_passes"] or passed[1] < bars["found"]:
        raise SystemExit(f"not looked at: {passed[1]:.0%} of planted effects are found and {bars['found']:.0%} are asked, {passed[0]:.0%} pass without one")
    row = {"name": spec_path.stem, "spec_sha256": sha, "family": spec["family"], "phase": "design", "setting": dataclasses.asdict(how)}
    if not record_trial({**row, "verdict": "OPENED"}, path=ledger):
        raise RuntimeError("the look could not be recorded, so it is not taken")
    out = _alone((None, 0.0))
    verdict = "PASS" if learner.passes(out, float(spec["level"])) else "NO"
    record_trial({**row, **out, "verdict": verdict}, path=ledger)
    print(json.dumps({k: round(v, 4) for k, v in out.items()} | {"verdict": verdict}))
    return 0


def published_signals() -> list[dict]:
    return [breadth.parse_signal(s) for s in json.loads(prereg.load_spec(ROOT / "docs/research/specs/l1-learned-alpha.spec")["signals"])]


@dataclasses.dataclass
class Bench:
    """Where the measurements are made. Tests put another in its place."""

    replay: Path
    settings: dict[str, str]
    workers: int
    looks: Path
    server: str = "http://127.0.0.1:11439"
    model: str = "qwen3-coder:30b"   # published before the exam's years begin, so it cannot know them
    _tables: tuple[Setting, Tables] | None = None

    def tables(self, how: Setting) -> Tables:
        if self._tables is None or self._tables[0] != how:
            self._tables = how, [load(phase, self.replay, published_signals(), how, self.workers) for phase in PERIODS]
        return self._tables[1]

    def whole(self, how: Setting) -> dict[str, Any]:
        """What does not depend on the worlds. The daemon runs the last weeks of the design years."""
        tables = self.tables(how)
        done = plans(tables, how)
        net = np.concatenate([whole["net"] for _, whole in done])
        return {"error_pct": alpha_loop.verdict(net)["se_pct"], **chain(tables[-1][0].panel, done[-1][0], how, _funds(self.replay), self.replay.parent, self.settings), **checked()}

    def worlds(self, how: Setting, block: int) -> dict[str, Any]:
        return worlds(self.tables(how), how, block, self.workers)

    def look(self, how: Setting, chance: Setting | None = None) -> dict[str, Any]:
        return look(self.replay, published_signals(), how, self.workers, self.tables(how), self.looks, chance)

    def propose(self, how: Setting, tried: list[dict[str, Any]], seed: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Formulas of the language model and ones drawn by chance, each with its fate at the screen. No return is read."""
        known = {formula.Formula.read(r["idea"]) for r in tried if not r["fate"].startswith("refused")}
        said: list[tuple[formula.Formula, str]] = []
        refused: list[dict[str, Any]] = []
        for ask in range(ASKS):  # it is told at once what was refused and why, so that a look is not spent on a few
            told = [*tried, *({"idea": x.text, "fate": "written already, waits for the screen"} for x, _ in said), *refused]
            reply = requests.post(f"{self.server}/api/chat", json=explore.question(self.model, told, 100 * seed + ask), timeout=3600)
            reply.raise_for_status()
            good, bad = explore.answers(reply.json()["message"]["content"], known | {x for x, _ in said})
            said, refused = said + good, refused + bad
            if len(said) >= explore.ASKED:
                break
        if not said:
            raise RuntimeError(f"the model wrote no valid new formula: {[r['fate'] for r in refused]}")
        written = [x for x, _ in said]
        drawn = explore.by_chance(np.random.default_rng((7, seed)), written * explore.CHANCES, known | set(written))
        out = []
        for new in (written, drawn):
            table, _ = load("dev", self.replay, published_signals(), dataclasses.replace(how, ideas=(*how.ideas, *(x.text for x in new))), self.workers)
            if wrong := explore.looks_ahead(table.panel, new, [table.start + 200, table.end - 3]):
                raise AssertionError(f"these scores change when the future is deleted, so the interpreter is wrong: {wrong}")
            out.append(explore.screen(table.steps(), new, table.how.cost))
        return [*({**got, "reason": why} for got, (_, why) in zip(out[0], said, strict=True)), *refused], out[1]


def checked() -> dict[str, float]:
    return {k: v["value"] for k, v in json.loads(FACTS.read_text(encoding="utf-8")).items()} if FACTS.exists() else {}


# --- the loop -------------------------------------------------------------------------------------


def holds(goal: dict[str, Any], seen: dict[str, Any]) -> bool:
    x = seen.get(goal["metric"])
    return x is not None and {">=": x >= goal["bar"], "<=": x <= goal["bar"], ">": x > goal["bar"]}[goal["op"]]


def distance(goal: dict[str, Any], seen: dict[str, Any]) -> float:
    """How far a goal is from holding, as a share of its bar. Not measured is further than anything measured."""
    x = seen.get(goal["metric"])
    return float("inf") if x is None else abs(x - goal["bar"]) / max(abs(goal["bar"]), 1.0)


def decide(goals: dict[str, Any], rows: list[dict[str, Any]], changes: list[dict[str, Any]]) -> tuple[str, Any]:
    """What follows the last round: begin, try a listed change, look, explore (the loop's own ideas), think (why) or ready."""
    if not rows or rows[-1].get("measure", 1) != MEASURE:
        return "begin", None
    looks, rows = _looks(rows) + BY_HAND, rows[max(i for i, r in enumerate(rows) if i == 0 or r["kind"] == "begin"):]
    seen, tried = rows[-1]["now"], {r["change"] for r in rows if r.get("change")}
    has = json.loads(json.dumps(rows[-1]["setting"]))
    tried |= {c["name"] for c in changes if all(k in has and has[k] == v for k, v in c["set"].items())}  # already in the setting
    missing = sorted((g for g in goals["small"] if not holds(g, seen)), key=lambda g: -distance(g, seen))
    if not missing:
        return "ready", None
    money = all(g.get("look") for g in missing)  # looked at last, and only when all else holds
    if money and looks >= goals["looks_at_design_years"]:
        return "think", "every look at the design years is used"
    if money and not any(g["metric"] in seen for g in missing if g["id"] == "G1") and any(g["id"] == "G1" for g in missing):
        return "look", None
    stuck = []
    for goal in missing:
        spent = [r for r in rows if r.get("goal") == goal["metric"]][-goals["rounds_without_progress"]:]
        if len(spent) == goals["rounds_without_progress"] and not any(r["kept"] for r in spent):
            stuck.append(goal["metric"])
            continue
        if goal.get("look") and not money:
            continue
        for change in changes:
            if change["name"] not in tried and goal["metric"] in change["for"]:
                return "try", {**change, "goal": goal["metric"]}
        if money:
            return "explore", {"name": f"own ideas, round {len(rows)}", "goal": goal["metric"], "set": {}}
    left = ", ".join(g["metric"] for g in missing)
    return "think", f"no untried change for: {left}" + (f"; no progress in {goals['rounds_without_progress']} rounds on {', '.join(stuck)}" if stuck else "")


def _looks(rows: list[dict[str, Any]]) -> int:
    return sum(r.get("looks", 0) for r in rows)


def helped(goal: dict[str, Any], before: list[dict[str, Any]], after: list[dict[str, Any]]) -> bool:
    """Better in both sets of worlds: by two standard errors in the first and at all in the second. Others by a fiftieth."""
    per_world = {"found": "sure", "found_text": "sure_text", "reaches_account_pct": "reached"}.get(goal["metric"])
    if per_world and all(per_world in x for x in before):
        gain = [np.array(a[per_world]) - np.array(b[per_world]) for a, b in zip(after, before, strict=True)]
        t = gain[0].mean() / max(gain[0].std(ddof=1) / len(gain[0]) ** 0.5, 1e-9)
        return bool(t > 2 and gain[1].mean() > 0)
    sign = -1 if goal["op"] == "<=" else 1
    was, now = ([x.get(goal["metric"]) for x in side] for side in (before, after))
    if None in now:
        return False
    return None in was or all(sign * (n - w) > 0.02 * abs(w) for n, w in zip(now, was, strict=True))


def _joined(whole: dict[str, Any], sets: list[dict[str, Any]]) -> dict[str, Any]:
    noise = [e for s in sets for e in s.get("world_errors", [])]
    if noise and not min(noise) <= whole["error_pct"] <= max(noise):  # as until 2026-12-31: 90% "found" in worlds of half the real noise
        raise RuntimeError(f"the worlds are not like the real portfolio: its error is {whole['error_pct']:.2f}, theirs {min(noise):.2f} to {max(noise):.2f}")
    out = {k: v for k, v in whole.items() if not isinstance(v, list)}
    return out | {k: float(np.mean([s[k] for s in sets])) for k in sets[0] if not isinstance(sets[0][k], list)}


def one_round(bench: Any, goals: dict[str, Any], rows: list[dict[str, Any]], step: tuple[str, Any]) -> dict[str, Any]:
    number, kind, change = len(rows), *step
    kept = Setting(**rows[-1]["setting"]) if rows else Setting()
    began = time.time()
    if kind == "look":
        return {"round": number, "kind": kind, "setting": dataclasses.asdict(kept), "looks": 1, "now": rows[-1]["now"] | bench.look(kept)}
    blocks = (2 * number, 2 * number + 1)  # worlds no earlier round used
    if kind == "begin":
        whole = bench.whole(kept)
        now = _joined(whole, [bench.worlds(kept, b) for b in blocks])
        return {"round": number, "kind": kind, "setting": dataclasses.asdict(kept), "now": now, "notes": _notes(whole), "minutes": _since(began)}
    new, chance, ideas, count = Setting(**{**dataclasses.asdict(kept), **change["set"]}), None, [], 0
    if kind == "explore":
        said, drawn = bench.propose(kept, [i for r in rows for i in r.get("ideas", [])], number)
        ideas, passed = said, [[i for i in side if i["fate"].startswith("passed")] for side in (said, drawn)]
        count = min(MOST_IDEAS, *map(len, passed))
        if not count:
            return {"round": number, "kind": kind, "change": change["name"], "goal": change["goal"], "kept": False, "lost": [], "looks": 0,
                    "setting": dataclasses.asdict(kept), "now": rows[-1]["now"], "ideas": ideas, "minutes": _since(began)}
        new, chance = (dataclasses.replace(kept, ideas=(*kept.ideas, *(i["idea"] for i in side[:count]))) for side in passed)
    goal = next(g for g in goals["small"] if g["metric"] == change["goal"])
    was = rows[-1]["now"]
    before = [was | bench.worlds(kept, b) for b in blocks]
    whole = bench.whole(new)
    after = [whole | bench.worlds(new, b) for b in blocks]
    now = _joined(whole, after)
    lost = [g["metric"] for g in goals["small"] if not g.get("look") and holds(g, _joined(was, before)) and not holds(g, now)]
    missing = [g for g in goals["small"] if not g.get("look") and not holds(g, _joined(was, before))]
    lost += [g["metric"] for g in missing if helped(g, after, before)]  # further from a goal that did not hold either
    looks, money, shares = 0, {}, []
    if goal.get("look") and not lost:  # the last thing measured, so that neither a fault nor a change that is out already costs a look
        looks, money = 1, {k: was[k] for k in ("proposer_t",) if k in was} | (bench.look(new, chance) if chance else bench.look(new))
        shares = money.pop("shares", [])
        after = [a | money for a in after]
        now = _joined(whole | money, after)
    helps = [g["metric"] for g in goals["small"] if (g is goal or (g in missing and g["metric"] in change.get("for", ()))) and helped(g, before, after)]
    richer = not looks or now["alpha_pct"] > was.get("alpha_pct", float("-inf"))  # not by more market risk
    ahead = next((g["bar"] for g in goals["small"] if g["metric"] == "proposer_t"), 2.0)
    keep = richer and not lost and (bool(looks) and now["proposer_t"] >= ahead if chance else bool(helps))
    for i, share in zip(passed[0][:count] if chance else [], shares[-count:] if looks else [None] * count, strict=True):  # what the next proposal learns from
        i["fate"] = ("dropped: with this batch the loop finds planted effects less well" if share is None else
                     f"{'kept' if keep else 'dropped: the whole did not earn more, or not clearly more than with formulas drawn by chance'}; the learner gave it {share:.1%} of the weight")
    if not keep:
        now, tried = was if looks else _joined(was, before), now
    else:
        tried = now
        if not looks:  # another portfolio: what it earned was not looked at
            now = {k: v for k, v in now.items() if k not in LOOKED}
    return {"round": number, "kind": kind, "change": change["name"], "goal": change["goal"], "kept": keep, "helps": helps, "lost": lost, "looks": looks,
            "setting": dataclasses.asdict(new if keep else kept), "was": was if looks else _joined(was, before), "tried": tried, "now": now,
            **({"ideas": ideas} if ideas else {}), "notes": _notes(whole), "minutes": _since(began)}


def _notes(whole: dict[str, Any]) -> list[str]:
    return [*whole.get("examples", []), *whole.get("different", [])]


def _since(began: float) -> float:
    return round((time.time() - began) / 60, 1)


def run(bench: Any, ledger: Path = LEDGER, goals_path: Path = GOALS, changes_path: Path = CHANGES, limit: int = 100) -> int:
    text = goals_path.read_bytes()
    goals, sha = json.loads(text), hashlib.sha256(text).hexdigest()
    for _ in range(limit):
        rows = read_trials(ledger, strict=True)
        if any(r["goals_sha256"] != sha for r in rows):
            raise SystemExit("the goals were changed after the first round: the rounds stop here")
        step = decide(goals, rows, json.loads(changes_path.read_text(encoding="utf-8")))
        if step[0] in ("ready", "think"):
            show(goals, rows)
            print("ALL SMALL GOALS HOLD: the full test may be registered" if step[0] == "ready" else f"A NEW IDEA IS NEEDED: {step[1]}")
            return 0 if step[0] == "ready" else 3
        print(f"round {len(rows)}: {step[0]} {step[1]['name'] + ' for ' + step[1]['goal'] if step[1] else ''}", flush=True)
        for attempt in (1, 2):
            try:
                row = one_round(bench, goals, rows, step)
                break
            except Exception:
                traceback.print_exc()
                if attempt == 2:
                    print("THE ROUND FAILED TWICE: nothing recorded")
                    return 4
        if not record_trial({**row, "measure": MEASURE, "goals_sha256": sha}, path=ledger):
            raise SystemExit("the round could not be recorded")
        print("  " + ", ".join(f"{g['metric']} {_say(row['now'].get(g['metric']))}" for g in goals["small"]) + (f"; kept: {row['kept']}" if "kept" in row else ""), flush=True)
    return 3


def _say(x: Any) -> str:
    return "not measured" if x is None else f"{x:.3g}"


def show(goals: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    seen = rows[-1]["now"] if rows else {}
    print(f"{len(rows)} rounds, {_looks(rows) + BY_HAND} of {goals['looks_at_design_years']} looks at the design years. Setting: {rows[-1]['setting'] if rows else 'none'}")
    for g in goals["small"]:
        print(f"  {'holds ' if holds(g, seen) else 'NOT YET'} {g['id']} {g['metric']}: {_say(seen.get(g['metric']))}, bar {g['op']} {g['bar']} ({g['what']})")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("what", choices=["run", "show", "one", "funds", "signal"])
    p.add_argument("--spec", type=Path, help="for `signal`: the registered signal to look at once")
    p.add_argument("--registry", type=Path, default=None)
    p.add_argument("--trial-worlds", type=int, default=0, help="for `signal`: only SYNTHETIC effects, no look")
    p.add_argument("--set", type=json.loads, default={})
    p.add_argument("--replay", type=Path, default=signal_breadth.REPLAY)
    p.add_argument("--settings", type=Path, default=None, help="the deployment's settings file; nothing secret is taken from it")
    p.add_argument("--looks", type=Path, default=signal_breadth.LEDGER, help="the ledger every look at real returns is counted in")
    p.add_argument("--workers", type=int, default=24)
    p.add_argument("--server", default=Bench.server, help="the language model that proposes ideas")
    p.add_argument("--model", default=Bench.model)
    p.add_argument("--limit", type=int, default=100, help="rounds at most")
    args = p.parse_args(argv)
    if args.what == "show":
        show(json.loads(GOALS.read_text(encoding="utf-8")), read_trials(LEDGER, strict=True))
        return 0
    if args.what == "funds":
        fetch_funds(args.replay)
        return 0
    if args.what == "signal":
        with trial_session(args.replay.parent / "rounds.lock"):
            return signal(args.replay, args.spec, args.registry, args.workers, args.looks, args.trial_worlds)
    bench = Bench(args.replay, rehearse.settings(args.settings), args.workers, args.looks, args.server, args.model)
    if args.what == "one":
        how = Setting(**args.set)
        whole = bench.whole(how)
        print(json.dumps(_joined(whole, [bench.worlds(how, 0)]) | {"notes": _notes(whole)}, indent=1))
        return 0
    with trial_session(args.replay.parent / "rounds.lock"):
        return run(bench, limit=args.limit)


if __name__ == "__main__":
    raise SystemExit(main())
