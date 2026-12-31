"""A small language in which a model may write a signal, and the program that works it out. Research only.

A formula is up to `LINES` lines in Python's notation that end with `score = ...`:

    drop = -sum(ret, 63)
    cash = cash_flow / assets
    score = where(cash > 0, rank(drop) * rank(cash), 0)

**The text is never run.** `Formula` reads it into a tree and refuses everything but arithmetic, comparisons, `where`, the names in `DAILY` and
`COMPANY` and the operations in `OPS`; `score` walks the tree with numpy. There are no loops, attributes, imports, strings or files to
reach for, and the number of operations is bounded. What a formula reads is cut off before the day it is asked for (`Known`), so it cannot look ahead.

A value is either daily (sessions by companies, the last `breadth.LOOKBACK` of them) or one number a company. A missing number stays missing.
"""

from __future__ import annotations

import ast
import copy
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from autopoiesis.research import breadth, filings

Array = Any
LINES, LETTERS, STEPS, FAR = 12, 1500, 60, breadth.LOOKBACK

#: Prices are given as moves and dollars only: the level of an adjusted price knows of splits that came later.
DAILY: dict[str, tuple[Callable[[breadth.Panel, slice, Array], Array], str]] = {
    "ret": (lambda p, d, c: p.returns[d][:, c], "return of the day, close to close"),
    "excess": (lambda p, d, c: p.returns[d][:, c] - p.market[d][:, None], "the same less the average company's"),
    "overnight": (lambda p, d, c: p.overnight[d][:, c], "return from the last close to the open"),
    "intraday": (lambda p, d, c: p.returns[d][:, c] - p.overnight[d][:, c], "return from the open to the close"),
    "market": (lambda p, d, c: np.repeat(p.market[d][:, None], len(c), axis=1), "return of the average company"),
    "dollars": (lambda p, d, c: p.dollar[d][:, c], "dollars traded"),
    "spread": (lambda p, d, c: (p.high[d][:, c] - p.low[d][:, c]) / p.close[d][:, c], "highest less lowest price of the day, over the close"),
}


def _account(name: str) -> Callable[[Known], Array]:
    return lambda k: k.filed(name)


def _market_value(k: Known) -> Array:
    """The shares of the last report at the price of a share now. The price moves on by the return since the filing, so that a split in between does not count."""
    p, u, out = k.panel, k.u, k.filed("shares")
    now = breadth.last_known(p.close[u - 5:u][:, k.cols])
    for i, (c, row) in enumerate(zip(k.cols, k.rows("filings"), strict=True)):
        if row and np.isfinite(out[i]):
            days = slice(max(row[0] - 5, 0), row[0] + 1)
            out[i] *= breadth.last_known((p.price_floor[days] / p.close[days])[:, [c]])[0] * now[i]
    return out


#: What a filing says of the company, for the model. Each is also there as it was a year before.
ACCOUNTS: dict[str, str] = {
    "revenue": "revenue of the last twelve months, dollars, as are all accounts", "gross_profit": "revenue less cost of sales", "operating_income": "operating income",
    "income": "net income", "cash_flow": "operating cash flow", "overhead": "selling, general and administrative expense", "research": "research and development expense",
    "tax": "income tax expense", "stock_pay": "pay in shares", "depreciation": "depreciation and amortization", "capex": "money spent on plant and equipment",
    "buybacks": "money spent on its own shares", "dividends": "dividends paid", "acquisitions": "money spent on buying companies",
    "assets": "total assets", "cash": "cash", "receivables": "money customers owe", "inventory": "inventory", "property": "plant and equipment", "goodwill": "goodwill",
    "current_assets": "current assets", "current_liabilities": "current liabilities", "liabilities": "all liabilities", "equity": "shareholders' equity",
    "debt": "long-term debt", "shares": "number of shares",
}
COMPANY: dict[str, tuple[Callable[[Known], Array], str]] = {
    "price": (lambda k: breadth.last_known(k.panel.price_floor[k.u - 5:k.u][:, k.cols]), "last price of a share, dollars"),
    "size": (lambda k: np.median(k.panel.dollar[k.u - 63:k.u][:, k.cols], axis=0), "median dollars traded a day over 63 days"),
    "market_value": (_market_value, "number of shares times price"),
    "insiders": (lambda k: breadth.FIELDS["insider_net"][0](k.panel, k.u, 126, k.cols), "share of insiders who bought less the share who sold, 126 days"),
    "words_same": (lambda k: k.filed("text_same"), "how alike the words of the last report are to the one a year before, 0 to 1"),
    "words_report": (lambda k: k.filed("text_learned"), "what such changes of words in a report were followed by before"),
    "words_release": (lambda k: k.filed("releases_learned", "releases"), "the same for the last earnings release"),
    **{x + y: (_account(x + y), said) for x, said in ACCOUNTS.items() for y in ("", filings.YEAR_AGO)},
}

# --- operations -----------------------------------------------------------------------------------


def _over(how: Callable[[Array], Array]) -> Callable[..., Array]:
    """The last `w` days of `x`, `skip` days ago, made one number a company."""
    return lambda x, w, skip=0: how(x[len(x) - w - skip:len(x) - skip])


def _pair(how: Callable[[Array, Array], Array]) -> Callable[..., Array]:
    return lambda x, y, w: how(x[len(x) - w:], y[len(y) - w:])


def _slope(y: Array, x: Array) -> Array:
    dx, dy = x - x.mean(axis=0), y - y.mean(axis=0)
    return (dx * dy).mean(axis=0) / np.maximum((dx * dx).mean(axis=0), 1e-18)


def _apart(y: Array, x: Array) -> Array:
    """What a straight line through the companies leaves of `y`, given `x`."""
    ok = np.isfinite(x) & np.isfinite(y)
    out = np.full(len(y), np.nan)
    if ok.sum() >= 3:
        out[ok] = y[ok] - y[ok].mean() - _slope(y[ok], x[ok]) * (x[ok] - x[ok].mean())
    return out


def _known(x: Array) -> Array:
    return np.where(np.isfinite(x), x, np.nan)


def _where(c: Array, a: Array, b: Array) -> Array:
    return np.where(np.isnan(c), np.nan, np.where(c > 0, a, b))


#: name -> (what it does, what it takes, what it gives, one line for the model). d daily, c one number a company, e either, w days, s days to skip (may be left out), n number.
OPS: dict[str, tuple[Callable[..., Array], str, str, str]] = {
    "sum": (_over(lambda x: x.sum(axis=0)), "dws", "c", "sum(x, days, skip): sum over the last `days`, ending `skip` days ago"),
    "mean": (_over(lambda x: x.mean(axis=0)), "dws", "c", "mean"),
    "std": (_over(lambda x: x.std(axis=0)), "dws", "c", "standard deviation"),
    "highest": (_over(lambda x: x.max(axis=0)), "dws", "c", "largest day"),
    "lowest": (_over(lambda x: x.min(axis=0)), "dws", "c", "smallest day"),
    "median": (_over(lambda x: np.median(x, axis=0)), "dws", "c", "median day"),
    "skew": (_over(breadth.skew), "dws", "c", "skewness of the days"),
    "since_highest": (_over(lambda x: np.where(np.isnan(x).any(axis=0), np.nan, x[::-1].argmax(axis=0))), "dws", "c", "days since the largest day"),
    "fading": (_over(lambda x: (0.5 ** (np.arange(len(x))[::-1] / (len(x) / 4)) @ x) / (0.5 ** (np.arange(len(x)) / (len(x) / 4))).sum()), "dws", "c",
               "mean in which later days count more"),
    "corr": (_pair(breadth.corr), "ddw", "c", "corr(x, y, days): correlation"),
    "slope": (_pair(_slope), "ddw", "c", "slope(y, x, days): how much y moves with x"),
    "last": (lambda x: x[-1], "d", "c", "last(x): the last day"),
    "before": (lambda x, w: np.concatenate([np.full((w, x.shape[1]), np.nan), x[:-w]]), "dw", "d", "before(x, days): a daily measure as it was that many days earlier; only for daily measures, an account a year before is written with _year_ago"),
    "running": (lambda x: np.cumsum(x, axis=0), "d", "d", "running(x): the running total from day to day"),
    "rank": (lambda x: np.where(np.isfinite(x), breadth.level_ties(x, breadth.normal_scores(x)), np.nan), "c", "c", "rank(x): place among the companies as a normal score, average 0"),
    "apart": (_apart, "cc", "c", "apart(y, x): what is left of y once x is accounted for, across companies"),
    "abs": (np.abs, "e", "e", "abs(x)"),
    "sign": (np.sign, "e", "e", "sign(x)"),
    "log": (lambda x: np.log(np.where(x > 0, x, np.nan)), "e", "e", "log(x), missing at 0 and below"),
    "sqrt": (lambda x: np.sqrt(np.where(x >= 0, x, np.nan)), "e", "e", "sqrt(x), missing below 0"),
    "less": (np.minimum, "ee", "e", "less(x, y): the smaller one"),
    "more": (np.maximum, "ee", "e", "more(x, y): the larger one"),
    "clip": (lambda x, low, high: np.clip(x, low, high), "enn", "e", "clip(x, low, high)"),
    "filled": (lambda x, n: np.where(np.isnan(x), n, x), "en", "e", "filled(x, number): the number where x is missing"),
    "where": (_where, "eee", "e", "where(condition, x, y): x where the condition holds, else y"),
}
_BINARY: dict[type, Callable[[Array, Array], Array]] = {
    ast.Add: np.add, ast.Sub: np.subtract, ast.Mult: np.multiply, ast.Div: lambda a, b: a / np.where(b == 0, np.nan, b)}
_COMPARE: dict[type, Callable[[Array, Array], Array]] = {ast.Gt: np.greater, ast.Lt: np.less, ast.GtE: np.greater_equal, ast.LtE: np.less_equal}


# --- reading --------------------------------------------------------------------------------------


class Refused(ValueError):
    """The text is no formula; the message says why, in words a writer can use."""


def _refuse(why: str) -> Any:
    raise Refused(why)


@dataclass(frozen=True)
class Formula:
    """A formula that was read and found allowed. `text` is its one way of being written."""

    text: str
    _lines: tuple[tuple[str, ast.expr], ...] = field(repr=False, compare=False, default=())
    steps: int = field(compare=False, default=0)

    @classmethod
    def read(cls, text: str) -> Formula:
        if not isinstance(text, str) or len(text) > LETTERS:
            _refuse(f"longer than {LETTERS} letters")
        try:
            tree = ast.parse(text.strip())
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            _refuse("not written in Python's notation")
        lines: list[tuple[str, ast.expr]] = []
        shapes: dict[str, str] = {}
        if not 1 <= len(tree.body) <= LINES:
            _refuse(f"1 to {LINES} lines, no more")
        steps = sum(isinstance(n, ast.Call | ast.BinOp | ast.Compare | ast.BoolOp | ast.UnaryOp) for n in ast.walk(tree))
        if steps > STEPS:
            _refuse(f"more than {STEPS} operations")
        for line in tree.body:
            if not isinstance(line, ast.Assign) or len(line.targets) != 1 or not isinstance(line.targets[0], ast.Name):
                raise Refused("every line must be `name = ...`")
            name = line.targets[0].id
            if name in DAILY or name in COMPANY or name in OPS:
                _refuse(f"`{name}` has a meaning already")
            shapes[name] = _shape(line.value, shapes)
            lines.append((name, line.value))
        if lines[-1][0] != "score" or shapes["score"] != "c":
            _refuse("the last line must be `score = ...` and give one number a company")
        return cls(ast.unparse(tree), tuple(lines), steps)


def _whole(x: ast.expr, low: int) -> int:
    if isinstance(x, ast.Constant) and type(x.value) is int and low <= x.value <= FAR:
        return x.value
    return _refuse(f"days are a whole number from {low} to {FAR}, written out")


def _shape(x: ast.expr, shapes: Mapping[str, str]) -> str:
    """`d` daily, `c` one number a company, `n` one number; or a refusal."""
    if isinstance(x, ast.Constant):
        return "n" if isinstance(x.value, int | float) and not isinstance(x.value, bool) and abs(x.value) <= 1e12 else _refuse("only plain numbers")
    if isinstance(x, ast.Name):
        return "d" if x.id in DAILY else "c" if x.id in COMPANY else shapes[x.id] if x.id in shapes else _refuse(f"`{x.id}` is not known")
    if isinstance(x, ast.UnaryOp) and isinstance(x.op, ast.USub | ast.Not):
        return _shape(x.operand, shapes)
    if isinstance(x, ast.BinOp) and type(x.op) in _BINARY:
        return _wider([x.left, x.right], shapes)
    if isinstance(x, ast.BoolOp):
        return _wider(x.values, shapes)
    if isinstance(x, ast.Compare):
        return _wider([x.left, x.comparators[0]], shapes) if len(x.ops) == 1 and type(x.ops[0]) in _COMPARE else _refuse("compare two things with >, <, >= or <=")
    if not isinstance(x, ast.Call) or not isinstance(x.func, ast.Name) or x.func.id not in OPS or x.keywords:
        return _refuse(f"`{ast.unparse(x)[:60]}` is not allowed")
    name, takes, gives = x.func.id, OPS[x.func.id][1], OPS[x.func.id][2]
    if len(x.args) not in ({len(takes), len(takes) - 1} if takes.endswith("s") else {len(takes)}):
        _refuse(f"`{name}` takes {OPS[name][3]}")
    either, days = [], 0
    for want, a in zip(takes, x.args, strict=False):
        if want in "ws":
            days += _whole(a, 1 if want == "w" else 0)
            continue
        got = _shape(a, shapes)
        if (want in "dc" and got != want) or (want == "n" and got != "n"):
            _refuse(f"`{name}` needs {({'d': 'a daily measure', 'c': 'one number a company', 'n': 'a number'})[want]} there")
        either.append(got)
    if days > FAR or (name in ("std", "skew", "corr", "slope") and days < 3):
        _refuse(f"`{name}` needs 3 to {FAR} days, the skipped ones counted")
    return ("d" if "d" in either else "c" if "c" in either else "n") if gives == "e" else gives


def _wider(parts: list[ast.expr], shapes: Mapping[str, str]) -> str:
    got = {_shape(p, shapes) for p in parts}
    return "d" if "d" in got else "c" if "c" in got else "n"


# --- working it out -------------------------------------------------------------------------------


@dataclass
class Known:
    """What was known before session `u` about the companies `cols`."""

    panel: breadth.Panel
    u: int
    cols: Array
    _rows: dict[str, list[tuple[int, Mapping[str, float]] | None]] = field(default_factory=dict, repr=False)
    _values: dict[str, Array] = field(default_factory=dict, repr=False)

    def __call__(self, name: str) -> Array:
        if name not in self._values:
            self._values[name] = _known(DAILY[name][0](self.panel, slice(self.u - FAR, self.u), self.cols) if name in DAILY else COMPANY[name][0](self))
            self._values[name].setflags(write=False)
        return self._values[name]

    def rows(self, of: str) -> list[tuple[int, Mapping[str, float]] | None]:
        """Each company's last filing dated before `u`, if it is not too old."""
        if of not in self._rows:
            there: Mapping[str, list[Any]] = {"filings": self.panel.filings, "releases": self.panel.releases}[of]
            self._rows[of] = [next((r for r in reversed(there.get(self.panel.symbols[c], ())) if self.u - breadth.FILING_LIFE <= r[0] < self.u), None) for c in self.cols]
        return self._rows[of]

    def filed(self, name: str, of: str = "filings") -> Array:
        return np.array([r[1].get(name, np.nan) if r else np.nan for r in self.rows(of)], dtype=float)


def _work(x: ast.expr, said: Mapping[str, Array], known: Callable[[str], Array]) -> Array:
    if isinstance(x, ast.Constant):
        return np.float64(x.value) if isinstance(x.value, int | float) else np.nan  # `_shape` let nothing else through
    if isinstance(x, ast.Name):
        return said[x.id] if x.id in said else known(x.id)
    if isinstance(x, ast.UnaryOp):
        a = _work(x.operand, said, known)
        return -a if isinstance(x.op, ast.USub) else np.where(np.isnan(a), np.nan, a <= 0)
    if isinstance(x, ast.BinOp):
        return _known(_BINARY[type(x.op)](_work(x.left, said, known), _work(x.right, said, known)))
    if isinstance(x, ast.BoolOp):
        parts = [_work(v, said, known) for v in x.values]
        truth = [np.where(np.isnan(p), np.nan, p > 0) for p in parts]
        out = truth[0]
        for t in truth[1:]:
            out = np.minimum(out, t) if isinstance(x.op, ast.And) else np.maximum(out, t)
        return out
    if isinstance(x, ast.Compare):
        a, b = _work(x.left, said, known), _work(x.comparators[0], said, known)
        return np.where(np.isnan(a) | np.isnan(b), np.nan, _COMPARE[type(x.ops[0])](a, b))
    assert isinstance(x, ast.Call) and isinstance(x.func, ast.Name)
    how, takes, *_ = OPS[x.func.id]
    return _known(how(*(a.value if w in "ws" and isinstance(a, ast.Constant) else _work(a, said, known) for w, a in zip(takes, x.args, strict=False))))


def value(formula: Formula, known: Callable[[str], Array], many: int) -> Array:
    """The last line's number for each company."""
    said: dict[str, Array] = {}
    with np.errstate(all="ignore"):
        for name, x in formula._lines:
            said[name] = _work(x, said, known)
    return np.broadcast_to(said["score"], (many,)).astype(float)


def score(formula: Formula, known: Known) -> Array:
    """As `breadth.score`: the companies in order, on a normal scale, equal ones level and missing ones 0."""
    x = value(formula, known, len(known.cols))
    return np.where(np.isfinite(x), breadth.level_ties(x, breadth.normal_scores(x)), 0.0)


def as_of(panel: breadth.Panel, u: int) -> breadth.Panel:
    """The panel with every session from `u` on deleted, to show that a formula did not need them."""
    out = copy.copy(panel)
    for name in ("open", "high", "low", "close", "volume", "price_floor", "returns", "overnight", "dollar", "market"):
        setattr(out, name, getattr(panel, name)[:u])
    for name in ("filings", "releases", "insiders", "holdings"):
        setattr(out, name, {k: [r for r in rows if r[0] < u] for k, rows in getattr(panel, name).items()})
    return out


# --- the control ----------------------------------------------------------------------------------

_DAYS = (5, 10, 21, 42, 63, 126, 252)


def by_chance(rng: Any, steps: int) -> Formula:
    """A formula of `steps` operations or one more or less, put together at random from the same names and operations. It has no reason."""
    def pick(x: Any) -> Any:
        return x[int(rng.integers(len(x)))]

    def daily(n: int) -> str:
        if n <= 0:
            return str(pick(sorted(DAILY)))
        if n == 1 or rng.random() < 0.5:
            return str(pick([f"abs({daily(n - 1)})", f"sign({daily(n - 1)})", f"before({daily(n - 1)}, {pick(_DAYS[:4])})"]))
        left = int(rng.integers(n))
        return f"({daily(left)} {pick('+-*')} {daily(n - 1 - left)})"

    def company(n: int) -> str:
        if n <= 0:
            return str(pick(sorted(COMPANY)))
        kind = rng.random()
        if n == 1 or kind < 0.35:
            over = [k for k, (_, takes, *_) in OPS.items() if takes == "dws"]
            if rng.random() < 0.8:
                return f"{pick(over)}({daily(n - 1)}, {pick(_DAYS)})"
            left = int(rng.integers(n))
            return f"{pick(['corr', 'slope'])}({daily(left)}, {daily(n - 1 - left)}, {pick(_DAYS[2:])})"
        if kind < 0.5:
            return f"-{company(n - 1)}"
        if n >= 4 and kind < 0.65:
            a, b = sorted(int(x) for x in rng.integers(0, n - 1, 2))
            return f"where(rank({company(a)}) > 0, {company(b - a)}, {company(n - 3 - b if n - 3 - b > 0 else 0)})"
        if n >= 3:
            left = int(rng.integers(n - 2))
            return f"(rank({company(left)}) {pick('+-*')} rank({company(n - 3 - left)}))"
        return f"rank({company(n - 1)})"

    while True:
        try:
            made = Formula.read(f"score = {company(steps)}")
        except Refused:
            continue
        if abs(made.steps - steps) <= 1:
            return made
