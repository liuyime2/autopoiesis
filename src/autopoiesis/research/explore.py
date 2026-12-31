"""New signals for the learned portfolio: a language model writes formulas, and what each must show before a return is read. Research only.

The method is docs/research/METHOD.md. The learner already weighs every basic signal and any sum of them, so what can add something is
what no sum of them says: a condition, a ratio of accounts, one move measured against another. It is written in the small language of
`formula`, with a reason. The text is read and worked out by our own program and never run.

`screen` reads scores, positions and what they trade. It never reads what they earned, so it may be used without limit, and the writer is
told what became of a formula there and never what it earned.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping, Sequence
from typing import Any

import numpy as np

from autopoiesis.research import alpha_loop, breadth, formula
from autopoiesis.research.formula import Formula, Refused

Array = Any
ASKED = 12
#: Fixed before any idea was judged: the share of companies it speaks about, and its likeness to the nearest signal there is. What an idea
#: costs to trade is reported; the learner charges it.
COVERS, ALIKE = 0.5, 0.7
#: Formulas drawn by chance for each one written: enough that as many pass the screen.
CHANCES = 3


def question(model: str, tried: Sequence[Mapping[str, Any]], seed: int) -> dict[str, Any]:
    """What the writer is asked. It sees the language and what became of earlier formulas at the screen."""
    form = {"type": "object", "required": ["ideas"], "properties": {"ideas": {"type": "array", "minItems": ASKED, "maxItems": ASKED, "items": {
        "type": "object", "required": ["reason", "lines"], "properties": {"reason": {"type": "string"},
                                                                        "lines": {"type": "array", "minItems": 1, "maxItems": formula.LINES, "items": {"type": "string"}}}}}}}
    names = lambda table: "\n".join(f"- {k}: {v[-1]}" for k, v in table.items())  # noqa: E731
    company = names({k: v for k, v in formula.COMPANY.items() if k.removesuffix(formula.filings.YEAR_AGO) not in formula.ACCOUNTS})
    accounts = "\n".join(f"- {k}: {v}" for k, v in formula.ACCOUNTS.items())
    past = "\n".join(f"- {'; '.join(r['idea'].splitlines())} => {r['fate']}" for r in tried[-24:]) or "- none yet"
    text = f"""We hold large US companies against each other for a week at a time. Every week each company gets a score from each formula; a program weighs the scores.
Write {ASKED} new formulas whose score says which companies will do better or worse next week. Either direction will do.
For each, first give the reason in one sentence: who is on the other side of the trade, and why they do not stop. A formula without such a reason is worthless.

The program already has, over 5, 21, 63, 126 and 252 days: return, return less the market's, volatility, skewness, largest day, dollars traded and their trend, illiquidity,
overnight and intraday return, correlation of return and volume, nearness to the year's high, insiders, cash profit, accruals, change in profit. Do not write those again, nor sums of them.
Say what no sum of them says: a condition (a move that means one thing in some companies and another in others), a ratio of accounts, a change in one account against another.
Use long windows: what changes every week costs more to trade than it earns.

A formula is 1 to {formula.LINES} lines, each `name = expression`; the last is `score = expression` with one number a company. Write numbers of days out.
Allowed: + - * / > < >= <= and or not, numbers, the names and operations below, and your own names from earlier lines. Nothing else.

Daily measures (the last {formula.FAR} days; make one number of them with an operation such as mean):
{names(formula.DAILY)}
One number a company:
{company}
Accounts, one number a company (each is also there as it was a year before, for example `revenue{formula.filings.YEAR_AGO}`):
{accounts}
Operations on the days of a daily measure: name(x, days) or name(x, days, skip), where skip leaves out the most recent days:
{chr(10).join(f"- {k}: {v[3]}" for k, v in formula.OPS.items() if v[1] == "dws")}
Other operations:
{chr(10).join(f"- {k}: {v[3]}" for k, v in formula.OPS.items() if v[1] != "dws")}

The form only, this one has no meaning:
["a = rank(mean(spread, 42))", "b = rank(size / assets)", "score = where(a > 1, b, 0)"]

What became of earlier formulas. Do not repeat them; learn from why they were refused or dropped:
{past}"""
    return {"model": model, "stream": False, "format": form, "messages": [{"role": "user", "content": text}],
            "options": {"temperature": 0.8, "seed": seed, "num_ctx": 16384, "num_predict": 6000}}


def answers(text: str, known: Collection[Formula]) -> tuple[list[tuple[Formula, str]], list[dict[str, Any]]]:
    """The new and allowed formulas of a reply with their reasons, and the refused ones with why."""
    good: dict[Formula, str] = {}
    refused: list[dict[str, Any]] = []
    try:
        rows = json.loads(text)["ideas"]
    except (ValueError, KeyError, TypeError):
        return [], []
    for row in rows if isinstance(rows, list) else []:
        lines, reason = (row.get("lines"), row.get("reason")) if isinstance(row, dict) else (None, None)
        if not isinstance(lines, list) or not all(isinstance(x, str) for x in lines):
            continue
        written = "\n".join(lines)
        try:
            new = Formula.read(written)
            if new in known or new in good:
                raise Refused("it was there before")
            if not isinstance(reason, str) or not reason.strip():
                raise Refused("no reason")
        except Refused as why:
            refused.append({"idea": written[:formula.LETTERS], "fate": f"refused: {why}"})
        else:
            good[new] = " ".join(str(reason).split())[:300]
    return list(good.items()), refused


def by_chance(rng: Any, like: Sequence[Formula], known: Collection[Formula] = ()) -> list[Formula]:
    """The control: for each formula one as long, put together at random from the same names and operations."""
    out: list[Formula] = []
    for x in like:
        new = formula.by_chance(rng, x.steps)
        while new in out or new in known:
            new = formula.by_chance(rng, x.steps)
        out.append(new)
    return out


def looks_ahead(panel: breadth.Panel, ideas: Sequence[Formula], sessions: Sequence[int]) -> list[str]:
    """The formulas whose scores change when everything from the day on is deleted. There must be none: if there are, our program is wrong."""
    wrong = []
    for u in sessions:
        cols = breadth.eligible(panel, u)
        whole, cut = formula.Known(panel, u, cols), formula.Known(formula.as_of(panel, u), u, cols)
        wrong += [x.text for x in ideas if not np.array_equal(formula.score(x, whole), formula.score(x, cut))]
    return wrong


def screen(steps: Sequence[alpha_loop.Step], ideas: Sequence[Formula], cost: float) -> list[dict[str, Any]]:
    """What each idea covers, how like its nearest neighbour it is and what it costs. `steps` hold the signals there are first, then the ideas.

    An idea is compared with the signals there are and with the ideas before it that passed. No return is read.
    """
    many = steps[0].weights.shape[1]
    first = many - len(ideas)
    some = steps[len(steps) % 4::4]
    covers = np.mean([(np.abs(s.scores[:, first:]) > 1e-6).mean(axis=0) for s in some], axis=0)  # the same score for all is no view
    alike = np.zeros((many, many))
    for s in some:
        w = s.weights / np.maximum(np.linalg.norm(s.weights, axis=0), 1e-12)
        alike += w.T @ w / len(some)
    days = steps[-1].stop - steps[0].t
    costs = np.sum([s.traded for s in steps[1:]], axis=0) * 252 / days * cost * 100
    out: list[dict[str, Any]] = []
    fine = list(range(first))
    for i, x in enumerate(ideas):
        k = first + i
        near = float(max(abs(alike[k, j]) for j in fine))
        fate = ("dropped: it speaks about too few companies" if covers[i] < COVERS else
                "dropped: too like a signal there is" if near > ALIKE else f"passed the screen; to trade it costs {costs[k]:.1f}% a year")
        if fate.startswith("passed"):
            fine.append(k)
        out.append({"idea": x.text, "covers": round(float(covers[i]), 3), "alike": round(near, 3), "costs_pct": round(float(costs[k]), 2), "fate": fate})
    return out
