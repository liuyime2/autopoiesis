"""The language a model writes signals in: what it refuses, that it cannot look ahead, and that it counts rightly. All data here is SYNTHETIC."""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from autopoiesis.research import breadth, explore, formula
from autopoiesis.research.formula import Formula, Refused

DAYS, NAMES = 420, 40


def _panel(seed=1, change_from=None):
    rng = np.random.default_rng(seed)
    close = 50 * np.exp(np.cumsum(rng.normal(0, 0.02, (DAYS, NAMES)), axis=0))
    open_, volume = close * (1 + rng.normal(0, 0.005, close.shape)), rng.uniform(1e6, 5e6, close.shape)
    if change_from is not None:  # another future
        late = np.random.default_rng(99)
        close[change_from:] *= late.uniform(0.5, 2, close[change_from:].shape)
        open_[change_from:], volume[change_from:] = close[change_from:] * 1.01, volume[change_from:] * 7
    p = breadth.Panel([date(2020, 1, 1) + timedelta(days=i) for i in range(DAYS)], [f"S{i:02d}" for i in range(NAMES)], open_, np.maximum(open_, close) * 1.01,
                      np.minimum(open_, close) * 0.99, close, volume, price_floor=close)
    for i, s in enumerate(p.symbols):
        row = {x + y: float(rng.uniform(1, 9) * (1 + i)) for x in formula.ACCOUNTS for y in ("", "_year_ago")} | {"text_same": 0.9, "text_learned": float(rng.normal())}
        row["cash_profit"] = row["cash_flow"] / row["assets"]
        p.filings[s] = [(300, row)] + ([(change_from + 1, {k: -v for k, v in row.items()})] if change_from else [(400, {k: -v for k, v in row.items()})])
        p.insiders[s] = [(310, i, 1 if i % 3 else -1)]
    return p


def _score(panel, text, u):
    return formula.score(Formula.read(text), formula.Known(panel, u, np.arange(NAMES)))


@pytest.mark.parametrize("text", [
    "import os\nscore = size", "score = __import__('os')", "score = size.real", "score = open('x')", "score = eval('1')", "score = [size][0]",
    "score = (lambda: size)()", "for i in size:\n  score = i", "score = size if 1 else size", "score = sum(ret, 63, days=2)", "score = 'size'", "score = True * size",
    "score = {}", "score = f'{size}'", "score = size ** 2", "score = size @ size", "score = (x := size)", "score = [x for x in size]", "score, b = size, size",
    "score = sum(ret, 253)", "score = sum(ret, 200, 60)", "score = sum(ret, 0)", "score = sum(ret, -5)", "score = sum(ret, 5.0)", "score = before(ret, 1000)",
    "n = 63\nscore = sum(ret, n)", "score = ret", "score = 1", "x = size", "score = nothing", "size = price\nscore = size", "score = sum(size, 5)", "score = rank(ret)",
    "score = 0 < size < 1", "score = std(ret, 1)", "score = size + 1e400", "score = size + " + "9" * 1000, "score = " + "-" * 200 + "size",
    "score = " + "(" * 700 + "size" + ")" * 700, "score = " + "+".join(["size"] * 300), "\n".join(["a = size"] * 13 + ["score = a"]), "", "score = size\nscore = ", 7,
    "del size", "score = size; import os", "'''text'''\nscore = size", "score: int = size", "score += size", "score = print(size)", "global score\nscore = size",
])
def test_whatever_is_not_arithmetic_on_the_given_names_is_refused(text):
    with pytest.raises(Refused):
        Formula.read(text)


def test_no_part_of_the_program_can_run_a_text():
    source = (breadth.__file__.replace("breadth.py", "formula.py"))
    code = open(source, encoding="utf-8").read().split('"""', 2)[2]
    assert not any(word in code for word in ("eval(", "exec(", "compile(", "__import__", " open(", "subprocess"))


def test_the_same_numbers_as_the_signals_there_are():
    p = _panel()
    u, cols = 350, np.arange(NAMES)
    for name, w, text in (("return", 63, "score = sum(ret, 63)"), ("volatility", 126, "score = std(excess, 126)"), ("max_return", 21, "score = highest(ret, 21)"),
                          ("skewness", 252, "score = skew(excess, 252)"), ("overnight_return", 63, "score = sum(overnight, 63)"), ("cash_profit", 252, "score = cash_flow / assets"),
                          ("intraday_return", 21, "score = sum(intraday, 21)"), ("idio_return", 126, "score = sum(excess, 126) / more(std(excess, 63), 0.0001)"),
                          ("price_volume_corr", 63, "score = corr(excess, log(1 + dollars), 63)"),
                          ("illiquidity", 63, "score = log(mean(abs(ret) / more(dollars, 1), 63) + 0.000000000000001)"),
                          ("volume_trend", 21, "score = log(1 + mean(dollars, 21)) - log(1 + mean(dollars, 252))")):
        there = breadth.score(p, breadth.parse_signal({"terms": [{"field": name, "window": w, "sign": 1}]}), u, cols)
        assert np.allclose(_score(p, text, u), there), name


def test_every_operation_by_hand():
    x = np.array([[1.0, 4], [2, 3], [4, np.nan]])
    c = {"d": x, "a": np.array([1.0, np.nan]), "b": np.array([-2.0, 5])}
    ops = {k: v[0] for k, v in formula.OPS.items()}
    assert ops["sum"](x, 2)[0] == 6 and ops["sum"](x, 2, 1).tolist() == [3, 7] and ops["last"](x)[0] == 4
    assert ops["before"](x, 1)[1].tolist() == [1, 4] and np.isnan(ops["before"](x, 1)[0]).all() and ops["running"](x)[1].tolist() == [3, 7]
    assert ops["since_highest"](x, 3)[0] == 0 and ops["since_highest"](x[:2], 2).tolist() == [0, 1] and np.isnan(ops["since_highest"](x, 3)[1])
    assert ops["where"](np.array([1.0, 0, np.nan]), np.ones(3), np.zeros(3)).tolist()[:2] == [1, 0] and np.isnan(ops["where"](np.array([np.nan]), c["b"][:1], c["b"][:1])[0])
    assert ops["filled"](c["a"], 0).tolist() == [1, 0] and np.isnan(ops["log"](c["b"])[0]) and ops["clip"](c["b"], -1, 1).tolist() == [-1, 1]
    line = np.arange(5.0)
    assert np.allclose(ops["apart"](3 * line + 1, line), 0) and np.allclose(ops["slope"](3 * x[:2], x[:2], 2), 3)
    assert np.allclose(ops["fading"](np.ones((8, 2)), 8), 1) and ops["fading"](np.array([[0.0], [0], [0], [1]]), 4)[0] > 0.25


def test_missing_numbers_stay_missing_and_give_no_view():
    p = _panel()
    p.filings["S03"] = []
    cols = np.arange(NAMES)
    for text in ("score = income", "score = where(income > 90, 1, -1) * rank(size)", "score = where(income > 0 and size > 0, size, -size)", "score = size / (income - income)"):
        assert _score(p, text, 350)[3] == 0.0
    assert np.unique(_score(p, "score = sign(income - 90)", 350)).size == 3  # equal ones stay equal


def test_a_split_after_the_report_does_not_change_what_a_company_is_worth():
    p = _panel()
    p.price_floor = p.close.copy()
    p.price_floor[:320] *= 2  # two shares for one on session 320, after the report on 300
    k = formula.Known(p, 350, np.arange(NAMES))
    assert np.allclose(k("market_value"), k("shares") * 2 * p.close[349])
    assert np.allclose(k("price"), p.close[349])


def test_no_name_and_no_formula_sees_the_day_it_is_asked_for():
    u, rng = 350, np.random.default_rng(5)
    one, other = _panel(), _panel(change_from=u)
    here, there = (formula.Known(p, u, np.arange(NAMES)) for p in (one, other))
    every = [f"score = last({d})" for d in formula.DAILY] + [f"score = {c}" for c in formula.COMPANY]
    for f in [*map(Formula.read, every), *(formula.by_chance(rng, int(n)) for n in rng.integers(1, 14, 60))]:
        assert np.array_equal(formula.score(f, here), formula.score(f, there)), f.text
    assert not np.array_equal(_score(one, "score = last(ret)", u + 1), _score(other, "score = last(ret)", u + 1))


def test_chance_writes_valid_formulas_of_the_asked_length_and_repeats_with_its_seed():
    for n in range(1, 25):
        f = formula.by_chance(np.random.default_rng(n), n)
        assert abs(f.steps - n) <= 1 and Formula.read(f.text) == f and f == formula.by_chance(np.random.default_rng(n), n)


def test_deleting_the_future_shows_an_interpreter_that_reads_it(monkeypatch):
    p, ideas = _panel(), [Formula.read("score = sum(ret, 21)"), Formula.read("score = income / market_value")]
    monkeypatch.setattr(breadth, "eligible", lambda panel, u: np.arange(NAMES))
    assert explore.looks_ahead(p, ideas, [330, 380]) == []
    monkeypatch.setitem(formula.DAILY, "ret", (lambda p, d, c: p.returns[d.start + 1:d.stop + 1][:, c], "a day too late"))
    assert explore.looks_ahead(p, ideas, [330]) == ["score = sum(ret, 21)"]
