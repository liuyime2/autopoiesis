"""New ideas for the learned portfolio: who proposes them, and what each must show before a return is read. Research only.

The method is docs/research/METHOD.md. The learner already weighs every basic signal and any sum of them, so an idea that adds something
is a condition: one basic signal that matters more, or turns round, where another is high. It is written as the product of two basic
signals, which `breadth.score` already knows. A proposer names two fields and two windows and gives a reason. It writes no code.

`screen` reads scores, positions and what they trade. It never reads what they earned, so it may be used without limit.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from autopoiesis.research import alpha_loop, breadth, own_alpha

Array = Any
Idea = tuple[str, int, str, int]
MENU = tuple(sorted(set(breadth.FIELDS) - set(own_alpha.LEFT_OUT)))
ASKED = 12
#: Fixed before any idea was judged: the share of companies it speaks about, and its likeness to the nearest signal there is. They remove only
#: what cannot help: of 60 ideas drawn by chance 51 pass. What an idea costs to trade is reported; the learner charges it.
COVERS, ALIKE = 0.5, 0.7


def idea(raw: Mapping[str, Any] | Sequence[Any]) -> Idea:
    """Two different basic signals from the menu, in one order, or ValueError."""
    a = [(raw["first"], raw["first_window"]), (raw["second"], raw["second_window"])] if isinstance(raw, Mapping) else [tuple(raw[:2]), tuple(raw[2:])]
    if any(f not in MENU for f, _ in a):
        raise ValueError(f"not on the menu: {a}")
    a = sorted((f, breadth.WINDOWS[-1] if f in own_alpha.FLAT else w) for f, w in a)
    breadth.parse_signal(_product(a))
    return (*a[0], *a[1])


def _product(two: Sequence[tuple[str, int]]) -> dict[str, Any]:
    return {"combine": "product", "terms": [{"field": f, "window": w, "sign": 1} for f, w in two]}


def signal(x: Idea) -> dict[str, Any]:
    return breadth.parse_signal(_product((x[:2], x[2:])))


def by_chance(rng: Any, count: int, known: Sequence[Idea] = ()) -> list[Idea]:
    """The control: as many ideas, drawn evenly from the same menu."""
    out: list[Idea] = []
    while len(out) < count:
        f, w = rng.choice(MENU, 2), rng.choice(breadth.WINDOWS, 2)
        try:
            new = idea((str(f[0]), int(w[0]), str(f[1]), int(w[1])))
        except ValueError:
            continue
        if new not in out and new not in known:
            out.append(new)
    return out


def question(model: str, tried: Sequence[Mapping[str, Any]], seed: int) -> dict[str, Any]:
    """What the proposer is asked. It sees the menu and what became of earlier ideas, and may answer only from the menu."""
    side = {"first": {"enum": list(MENU)}, "first_window": {"enum": list(breadth.WINDOWS)}, "second": {"enum": list(MENU)}, "second_window": {"enum": list(breadth.WINDOWS)}}
    form = {"type": "object", "required": ["ideas"], "properties": {"ideas": {"type": "array", "minItems": ASKED, "maxItems": ASKED, "items": {
        "type": "object", "required": ["reason", *side], "properties": {"reason": {"type": "string"}, **side}}}}}
    told = "\n".join(f"- {f}: {breadth.FIELDS[f][1]}" for f in MENU)
    past = "\n".join(f"- {' x '.join(f'{f} over {w}' for f, w in (r['idea'][:2], r['idea'][2:]))}: {r['fate']}" for r in tried[-30:]) or "- none yet"
    text = f"""We hold about 500 large US companies against each other for a week at a time. Each measure below is already used alone.
Propose {ASKED} pairs where the FIRST measure should predict next week's return differently depending on the SECOND.
For each, first give the reason in one sentence: who is on the other side of the trade, and why they do not stop. A pair without such a reason is worthless.
Prefer different kinds of measures, long windows (short ones cost more to trade than they earn), and measures known for most companies.

Measures:
{told}
Windows, in trading days: {', '.join(map(str, breadth.WINDOWS))}

What became of earlier ideas. Do not repeat them; learn from why they were dropped:
{past}"""
    return {"model": model, "stream": False, "format": form, "messages": [{"role": "user", "content": text}],
            "options": {"temperature": 0.8, "seed": seed, "num_ctx": 8192, "num_predict": 3000}}


def answers(text: str, known: Sequence[Idea]) -> list[tuple[Idea, str]]:
    """The new and valid ideas of a reply with their reasons. What is not on the menu is dropped."""
    out: dict[Idea, str] = {}
    try:
        rows = json.loads(text)["ideas"]
    except (ValueError, KeyError, TypeError):
        return []
    for row in rows if isinstance(rows, list) else []:
        try:
            new = idea(row)
        except (ValueError, KeyError, TypeError):
            continue
        reason = row.get("reason")
        if isinstance(reason, str) and reason.strip() and new not in known:
            out.setdefault(new, " ".join(reason.split())[:300])
    return list(out.items())


def screen(steps: Sequence[alpha_loop.Step], ideas: Sequence[Idea], cost: float) -> list[dict[str, Any]]:
    """What each idea covers, how like its nearest neighbour it is and what it costs. `steps` hold the basic signals first, then the ideas.

    An idea is compared with the basic signals and with the ideas before it that passed. No return is read.
    """
    many = steps[0].weights.shape[1]
    first = many - len(ideas)
    some = steps[len(steps) % 4::4]
    covers = np.mean([(s.scores[:, first:] != 0).mean(axis=0) for s in some], axis=0)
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
        fate = ("dropped: known for too few companies" if covers[i] < COVERS else
                "dropped: too like a signal there is" if near > ALIKE else "passed the screen")
        if fate.startswith("passed"):
            fine.append(k)
        out.append({"idea": list(x), "covers": round(float(covers[i]), 3), "alike": round(near, 3), "costs_pct": round(float(costs[k]), 2), "fate": fate})
    return out
