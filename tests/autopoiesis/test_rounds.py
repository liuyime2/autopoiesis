"""The loop of small rounds, and the chain it measures. SYNTHETIC prices, SIMULATED broker: evidence about the program, never about returns."""
from __future__ import annotations

import dataclasses
import json
import sys
import types
from datetime import date, timedelta
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import rounds as r
from autopoiesis.research import alpha_loop, breadth, explore, formula, long_only, own_alpha

GOALS = {"looks_at_design_years": 2, "rounds_without_progress": 3, "small": [
    {"id": "G2", "metric": "found", "op": ">=", "bar": 0.8, "what": ""}, {"id": "G2", "metric": "error_pct", "op": "<=", "bar": 1.0, "what": ""},
    {"id": "G1", "metric": "first_half_pct", "op": ">", "bar": 0, "what": "", "look": True}]}
CHANGES = [{"name": n, "for": [g], "set": s, "why": ""} for n, g, s in (
    ("a", "found", {"even_risk": True}), ("b", "error_pct", {"most": 0.1}), ("c", "first_half_pct", {"way": "matched"}))]


@pytest.fixture(autouse=True)
def _no_looks_by_hand(monkeypatch):
    monkeypatch.setattr(r, "BY_HAND", 0)


def _row(now, **more):
    return {"now": now, "setting": dataclasses.asdict(r.Setting()), "goals_sha256": "x", "kind": "try", "measure": r.MEASURE, **more}


def test_each_thing_that_can_follow_a_round():
    assert r.decide(GOALS, [], CHANGES)[0] == "begin"
    far = _row({"found": 0.1, "error_pct": 1.1})
    assert r.decide(GOALS, [far], CHANGES)[1]["name"] == "a"                                   # the goal furthest away first
    assert r.decide(GOALS, [_row({"found": 0.75, "error_pct": 2.5})], CHANGES)[1]["name"] == "b"
    old = _row({"found": 0.75, "error_pct": 2.5}, change="b", measure=1)
    assert r.decide(GOALS, [old], CHANGES)[0] == "begin"                                       # measured in another way: afresh
    assert r.decide(GOALS, [old, _row({"found": 0.75, "error_pct": 2.5}, kind="begin")], CHANGES)[1]["name"] == "b"
    fine = {"found": 0.9, "error_pct": 0.9}
    assert r.decide(GOALS, [_row(fine)], CHANGES) == ("look", None)                             # money only when all else holds
    assert r.decide(GOALS, [_row(fine | {"first_half_pct": -1.0}, looks=1)], CHANGES)[1]["name"] == "c"
    assert r.decide(GOALS, [_row(fine | {"first_half_pct": 0.5})], CHANGES) == ("ready", None)
    assert r.decide(GOALS, [_row(fine, looks=2)], CHANGES)[0] == "think"                        # the looks are used up
    poor = fine | {"first_half_pct": -1.0}
    assert r.decide(GOALS, [_row(poor, looks=1, change="c")], CHANGES)[0] == "explore"           # the list is used up: its own ideas
    assert r.decide(GOALS, [_row(poor, looks=2, change="c")], CHANGES)[0] == "think"
    assert r.decide(GOALS, [_row(poor, looks=0, change=c, goal="first_half_pct", kept=False) for c in "cde"], CHANGES)[0] == "think"
    assert r.decide(GOALS, [_row({"found": 0.1, "error_pct": 0.9}, change="a")], CHANGES)[0] == "think"  # nothing left to try
    stuck = [_row({"found": 0.1, "error_pct": 0.9}, change=c, goal="found", kept=False) for c in "xyz"]
    kind, why = r.decide(GOALS, stuck, CHANGES)
    assert kind == "think" and "no progress in 3 rounds on found" in why


class Bench:
    """Answers without measuring. `dies` stops the program in that call, as a kill would."""

    def __init__(self, dies=None):
        self.calls, self.blocks, self.dies = 0, [], dies

    def _count(self):
        self.calls += 1
        if self.dies and self.calls >= self.dies[0]:
            raise self.dies[1]

    def whole(self, how):
        self._count()
        return {"error_pct": 0.9 if how.most < 1 else 2.0, "examples": [], "different": []}

    def worlds(self, how, block):
        self._count()
        self.blocks.append(block)
        gain = 1.0 if how.even_risk else 0.0
        return {"found": 0.5 + 0.4 * gain, "sure": [i % 3 / 10 + gain for i in range(48)]}

    def look(self, how, chance=None):
        self._count()
        up = 0.6 if how.way == "matched" else 0.0
        out = {"first_half_pct": up - 0.2, "annual_pct": up - 0.1, "alpha_pct": up - 0.1}
        return out | ({"proposer_t": self.ahead, "annual_pct": 0.5, "alpha_pct": 0.5, "first_half_pct": 0.5, "shares": [0.02] * len(how.ideas)} if chance else {})

    ahead = 1.0

    def propose(self, how, tried, seed):
        self.told = tried
        fate = lambda i, x: {"idea": x.text, "fate": "dropped: too like a signal there is" if i == 0 else "passed the screen"}  # noqa: E731
        said, drawn = ([fate(i, x) for i, x in enumerate(explore.by_chance(np.random.default_rng(s), [formula.Formula.read("score = -size")] * 4))] for s in (seed, seed + 100))
        return [*said, {"idea": "import os", "fate": "refused: every line must be `name = ...`"}], drawn


@pytest.fixture
def files(tmp_path):
    (tmp_path / "goals.json").write_text(json.dumps(GOALS))
    (tmp_path / "changes.json").write_text(json.dumps(CHANGES))
    return tmp_path / "rounds.jsonl", tmp_path / "goals.json", tmp_path / "changes.json"


def test_rounds_follow_each_other_until_every_goal_holds(files):
    bench = Bench()
    assert r.run(bench, *files) == 0
    rows = [json.loads(x) for x in files[0].read_text().splitlines()]
    assert [x.get("change", x["kind"]) for x in rows] == ["begin", "b", "a", "look", "c"]
    assert rows[-1]["setting"] | {"ranks": [0, 500], "also": [], "ideas": []} == dataclasses.asdict(r.Setting(even_risk=True, most=0.1, way="matched")) | {"ranks": [0, 500], "also": [], "ideas": []}
    assert sum(x.get("looks", 0) for x in rows) == 2
    assert [sorted(set(bench.blocks[i:i + 4])) for i in (2, 6)] == [[2, 3], [4, 5]]  # each round has worlds of its own


def test_a_killed_program_goes_on_where_it_stopped(files):
    with pytest.raises(KeyboardInterrupt):
        r.run(Bench(dies=(6, KeyboardInterrupt())), *files)
    before = files[0].read_text()
    assert len(before.splitlines()) == 1
    assert r.run(Bench(), *files) == 0
    assert files[0].read_text().startswith(before)


def test_a_round_that_fails_twice_ends_the_program_and_records_nothing(files):
    bench = Bench(dies=(1, RuntimeError("no")))
    assert r.run(bench, *files) == 4 and bench.calls == 2 and not files[0].exists()


def test_the_goals_may_not_change_once_the_rounds_have_begun(files):
    assert r.run(Bench(), *files, limit=1) == 3
    files[1].write_text(files[1].read_text().replace("0.8", "0.5"))
    with pytest.raises(SystemExit, match="goals were changed"):
        r.run(Bench(), *files)


def test_a_change_that_breaks_another_goal_is_not_kept(files):
    class Worse(Bench):
        def worlds(self, how, block):
            return {**super().worlds(how, block), **({"found": 0.1, "sure": [-1.0] * 48} if how.most < 1 else {})}

    rows = [_row({"found": 0.9, "error_pct": 2.0}, kind="begin")]
    rows[0]["setting"]["even_risk"] = True
    got = r.one_round(Worse(), GOALS, rows, ("try", {**CHANGES[1], "goal": "error_pct"}))
    assert got["kept"] is False and got["lost"] == ["found"] and got["setting"]["most"] == 1.0


def test_a_change_that_is_already_in_the_setting_is_not_tried_again():
    row = _row({"found": 0.1, "error_pct": 0.9}, kind="begin")
    row["setting"] = row["setting"] | CHANGES[0]["set"]
    assert r.decide(GOALS, [row], CHANGES)[0] == "think"


@pytest.mark.parametrize(("harm", "kept"), [(0.0, True), (-1.0, False)])
def test_a_change_is_judged_on_every_missing_goal_it_is_listed_for(harm, kept):
    """It was tried for `found` and helps the error only: kept, unless it moves away from `found`."""
    class Calmer(Bench):
        def worlds(self, how, block):
            gain = harm if how.most < 1 else 0.0
            return {"found": 0.5 + gain / 10, "sure": [i % 3 / 10 + gain for i in range(48)]}

    rows = [_row({"found": 0.5, "error_pct": 2.0}, kind="begin")]
    got = r.one_round(Calmer(), GOALS, rows, ("try", {**CHANGES[1], "for": ["found", "error_pct"], "goal": "found"}))
    assert got["kept"] is kept and got["helps"] == ["error_pct"] and got["lost"] == ([] if kept else ["found"])


def _exploring(tmp_path, ahead):
    (tmp_path / "goals.json").write_text(json.dumps(GOALS | {"looks_at_design_years": 3}))
    (tmp_path / "changes.json").write_text(json.dumps(CHANGES[:2]))
    bench = Bench()
    bench.ahead = ahead
    code = r.run(bench, tmp_path / "rounds.jsonl", tmp_path / "goals.json", tmp_path / "changes.json")
    return code, bench, [json.loads(x) for x in (tmp_path / "rounds.jsonl").read_text().splitlines()]


def test_when_the_list_is_used_up_the_loop_tries_ideas_of_its_own(tmp_path):
    code, _, rows = _exploring(tmp_path, ahead=2.1)
    assert code == 0 and [x["kind"] for x in rows] == ["begin", "try", "try", "look", "explore"]
    assert len(rows[-1]["setting"]["ideas"]) == 3 and rows[-1]["ideas"][0]["fate"].startswith("dropped")
    assert "2.0% of the weight" in rows[-1]["ideas"][1]["fate"]


@pytest.mark.parametrize("ahead", [-0.5, 1.9])
def test_ideas_not_clearly_better_than_chance_are_dropped_and_the_next_proposal_is_told(tmp_path, ahead):
    code, bench, rows = _exploring(tmp_path, ahead=ahead)
    assert code == 3 and [x["kind"] for x in rows[-2:]] == ["explore", "explore"] and sum(x.get("looks", 0) for x in rows) == 3
    assert rows[-1]["setting"]["ideas"] == [] and rows[-1]["now"]["first_half_pct"] < 0
    assert [i["fate"][:7] for i in bench.told] == ["dropped"] * 4 + ["refused"]


def test_nothing_is_looked_at_when_the_batch_is_out_already(tmp_path):
    """The look comes last: a batch that harms another goal, or a fault while the worlds are measured, costs none."""
    class Harmed(Bench):
        ahead = 9.0

        def worlds(self, how, block):
            if how.ideas and self.breaks:
                raise TypeError("a fault")
            return {**super().worlds(how, block), **({"found": 0.1} if how.ideas else {})}

    kept = {**dataclasses.asdict(r.Setting(even_risk=True, most=0.1))}
    row = {"kind": "look", "looks": 1, "measure": r.MEASURE, "setting": kept, "now": {"found": 0.9, "error_pct": 0.9, "alpha_pct": -0.1, "first_half_pct": -0.2}}
    for Harmed.breaks in (True, False):
        bench = Harmed()
        bench.look = lambda *a: pytest.fail("a look was spent")
        try:
            got = r.one_round(bench, GOALS, [row], ("explore", {"name": "own ideas", "goal": "first_half_pct", "set": {}}))
        except TypeError:
            assert Harmed.breaks
    assert not got["kept"] and got["looks"] == 0 and got["lost"] == ["found"] and "less well" in got["ideas"][1]["fate"]


def test_the_worlds_are_measured_with_formulas_on_the_table(monkeypatch):
    """The first batch crashed here after its look was spent. SYNTHETIC prices."""
    p = _panel(sessions=1000, names=60)
    signals = [breadth.parse_signal({"terms": [{"field": "return", "window": 252, "sign": 1}]})]
    table = r.learner.Table(p, 270, 990, signals, 2, ideas=[formula.Formula.read("score = -sum(ret, 63) * rank(size)")])
    monkeypatch.setattr(r, "WORLDS", 2)
    got = r.worlds([(table, 340)], r.Setting(), 0, 2)
    assert len(got["sure"]) == 2 and np.isfinite(got["reaches_account_pct"])


def test_in_a_world_nothing_works_and_all_else_is_as_it_was():
    """The first worlds swapped the companies' scores and had half the real noise. SYNTHETIC prices."""
    signals = [breadth.parse_signal({"terms": [{"field": "return", "window": w, "sign": 1}]}) for w in (21, 252)]
    table = r.learner.Table(_panel(sessions=1000, names=60), 270, 990, signals, 2)
    real, one, again, other = table.steps(), table.steps(5), table.steps(5), table.steps(6)
    joined = lambda steps: np.concatenate([s.returns for s in steps])  # noqa: E731
    assert all(a.weights is b.weights and a.scores is b.scores and (a.t, a.stop) == (b.t, b.stop) for a, b in zip(real, one, strict=True))
    assert np.array_equal(joined(one), joined(again)) and not np.array_equal(joined(one), joined(other))
    apart = joined(real) - joined(real).mean(axis=0)
    assert np.allclose(np.abs(joined(one)), np.abs(apart)) and np.allclose(joined(one).T @ joined(one), apart.T @ apart)
    assert abs(np.mean([joined(table.steps(i)).mean(axis=0) for i in range(400)], axis=0)).max() < 0.2 * joined(real).std()


def test_worlds_unlike_the_real_portfolio_stop_the_round():
    sets = [{"found": 0.9, "world_errors": [0.32, 0.47]}, {"found": 0.9, "world_errors": [0.61]}]
    with pytest.raises(RuntimeError, match="not like the real portfolio"):
        r._joined({"error_pct": 0.86}, sets)
    assert r._joined({"error_pct": 0.5}, sets) == {"error_pct": 0.5, "found": 0.9}


def test_the_model_is_asked_again_until_the_batch_is_full(monkeypatch, tmp_path):
    asked = []

    def post(url, json, timeout):
        asked.append(json["messages"][0]["content"])
        lines = [["score = before(income, 252)"]] if len(asked) == 1 else [[f"score = mean(ret, {10 * len(asked) + k})"] for k in range(8)]
        body = __import__("json").dumps({"ideas": [{"reason": "x", "lines": x} for x in lines]})
        return types.SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"message": {"content": body}})

    table = types.SimpleNamespace(panel=None, start=0, end=9, steps=lambda: None, how=types.SimpleNamespace(cost=0))
    monkeypatch.setattr(r.requests, "post", post)
    monkeypatch.setattr(r, "load", lambda *a: (table, 0))
    monkeypatch.setattr(explore, "looks_ahead", lambda *a: [])
    monkeypatch.setattr(explore, "screen", lambda steps, new, cost: [{"idea": x.text, "fate": "passed the screen"} for x in new])
    said, drawn = r.Bench(tmp_path, {}, 1, tmp_path / "looks").propose(r.Setting(), [], 3)
    assert len(asked) == 3 and "needs a daily measure" in asked[1] and "waits for the screen" in asked[2]
    assert [x["fate"][:7] for x in said] == ["passed "] * 16 + ["refused"] and len(drawn) == 48


def test_luck_in_one_set_of_worlds_does_not_keep_a_change():
    goal, rng = GOALS["small"][0], np.random.default_rng(0)
    base = [{"sure": list(rng.normal(size=48))} for _ in range(2)]
    better = lambda *gains: [{"sure": [x + g for x in b["sure"]]} for b, g in zip(base, gains, strict=True)]  # noqa: E731
    assert r.helped(goal, base, better(1.0, 0.5)) and not r.helped(goal, base, better(1.0, -0.1)) and not r.helped(goal, base, better(0.0, 1.0))


def test_kept_back_years_and_companies_are_refused(monkeypatch):
    with pytest.raises(PermissionError):
        r.open_years("confirm", (0, 1500))
    with pytest.raises(PermissionError):
        r.open_years("exam", (0, 500))
    late = _panel(sessions=30, start=date(2025, 10, 20))
    monkeypatch.setattr(r.learner, "load", lambda *a: (late, 0, 30))
    with pytest.raises(PermissionError, match="after the design years"):
        r.load("dev", Path("."), [], r.Setting(), 1)


@pytest.mark.parametrize("wrong", [{"also": ("return",)}, {"way": "short"}, {"most": 0.0}, {"bps": 0}, {"factors": 100}, {"pool": 1e6}])
def test_a_change_cannot_leave_the_menu(wrong):
    with pytest.raises((ValueError, TypeError)):
        r.Setting(**wrong)


# --- ideas ----------------------------------------------------------------------------------------


def test_only_the_language_gets_through_and_the_writer_is_told_why():
    good = {"lines": ["a = sum(ret,  63)", "score = -a"], "reason": "Funds  sell losers."}
    rows = [good, good, {**good, "lines": ["import os", "score = size"]}, {**good, "reason": " ", "lines": ["score = size"]}, {"lines": "score = size"}, {**good, "lines": [7]}, "x"]
    said, refused = explore.answers(json.dumps({"ideas": rows}), [])
    assert [(f.text, why) for f, why in said] == [("a = sum(ret, 63)\nscore = -a", "Funds sell losers.")]
    assert [r["fate"] for r in refused] == ["refused: it was there before", "refused: every line must be `name = ...`", "refused: no reason"]
    assert explore.answers(json.dumps({"ideas": [good]}), [said[0][0]])[0] == [] and explore.answers("no", []) == ([], [])
    asked = explore.question("m", [{"idea": "score = size", "fate": "dropped: it speaks about too few companies"}, *refused], 1)["messages"][0]["content"]
    assert "score = size => dropped" in asked and "import os; score = size => refused" in asked
    assert all(f"- {name}: " in asked for name in (*formula.DAILY, *formula.ACCOUNTS, *formula.OPS, "market_value"))


def test_the_formulas_of_chance_are_as_long_as_the_ones_written():
    written = [formula.Formula.read(x) for x in ("score = -size", "score = rank(sum(ret, 63)) * rank(cash_flow / assets)")] * 3
    drawn = explore.by_chance(np.random.default_rng(1), written)
    assert len(set(drawn)) == 6 and all(abs(a.steps - b.steps) <= 1 for a, b in zip(written, drawn, strict=True)) and not set(drawn) & set(written)


def _steps(returns=1.0):
    rng = np.random.default_rng(0)
    out = []
    for i in range(12):
        z = np.random.default_rng(5).normal(size=(80, 5)) + rng.normal(size=(80, 5)) / 10
        z[:, 3] = z[:, 0] + rng.normal(size=80) / 10   # an idea that repeats a basic signal
        z[8:, 4] = 0.0                                 # one that is known for a tenth of the companies
        out.append(alpha_loop.Step(5 * i, 5 * i + 5, (2023, 1), np.arange(80), z / np.abs(z).sum(axis=0), z, returns * rng.normal(size=(5, 5)), np.ones(5) / 10))
    return out


def test_the_screen_drops_what_repeats_or_covers_little_and_reads_no_return():
    ideas = explore.by_chance(np.random.default_rng(2), [formula.Formula.read("score = -size")] * 3)
    got = explore.screen(_steps(), ideas, 0.001)
    assert [g["fate"] for g in got] == ["passed the screen; to trade it costs 0.5% a year", "dropped: too like a signal there is", "dropped: it speaks about too few companies"]
    assert got == explore.screen(_steps(returns=np.nan), ideas, 0.001)


def test_a_formula_that_says_the_same_of_every_company_says_nothing():
    """A constant comes out as 1e-17 and not 0; it once counted as a view of every company, and made the control weaker."""
    steps = _steps()
    for s in steps:
        s.scores[:, 2] = 1e-17
    assert explore.screen(steps, [formula.Formula.read("score = rank(last(market))")] * 3, 0.001)[0]["fate"] == "dropped: it speaks about too few companies"


def _past(seed, sessions=400):
    x = np.random.default_rng(seed).normal(size=(sessions, 6)) * np.array([1, 1, 1, 0.2, 1, 1]) / 100
    x[:, 3] += 0.0006  # small and sure
    return x


def test_a_quiet_signal_is_not_held_down_when_all_have_the_same_risk():
    how, still = alpha_loop.Learner(), np.zeros(6)
    share = [float((a := np.abs(own_alpha.believer(np.zeros(6), 1.0, even)(_past(1), still, how)))[3] / a.sum()) for even in (False, True)]
    assert share[1] > share[0]


def test_learning_goes_on_from_an_earlier_period_and_reads_nothing_later():
    steps = _steps()
    seen = []

    def believe(past, traded, how):
        seen.append(past.copy())
        return np.ones(5)

    before = np.full((7, 5), 0.5)
    got = alpha_loop.combine(steps, 80, 10, believe=believe, before=before)
    assert len(seen[0]) == 7 + 10 - breadth.DELAY and (seen[0][:7] == 0.5).all() and (seen[0][7:] == got["past"][:10 - breadth.DELAY]).all()


# --- what the account may hold --------------------------------------------------------------------


def _panel(sessions=420, names=90, start=date(2023, 1, 2), seed=3):
    rng = np.random.default_rng(seed)
    days = [d for i in range(sessions * 2) if (d := start + timedelta(days=i)).weekday() < 5][:sessions]
    move = np.outer(rng.normal(0, 0.008, sessions), rng.uniform(0.5, 1.5, names)) + rng.normal(0, 0.012, (sessions, names))
    close = np.linspace(20, 200, names) * np.cumprod(1 + move, axis=0)
    opened = close * (1 + rng.normal(0, 0.003, close.shape))
    symbols = [f"{chr(65 + i // 26)}{chr(65 + i % 26)}Q" for i in range(names)]
    return breadth.Panel(days, symbols, opened, close * 1.01, close * 0.99, close, rng.uniform(1e6, 2e6, close.shape), price_floor=close)


@pytest.mark.parametrize("way", ["top", "matched"])
def test_what_is_chosen_does_not_depend_on_later_prices(way):
    a, u, view = _panel(), 400, np.random.default_rng(1).normal(size=90)
    late = [x.copy() for x in (a.open, a.high, a.low, a.close, a.volume)]
    for x in late:
        x[u:] *= 2.0
    b = breadth.Panel(a.calendar, a.symbols, *late, price_floor=late[3])
    rule = long_only.Rule(way=way, names=30)
    got = [long_only.choose(p, u, np.arange(90), view, {}, rule) for p in (a, b)]
    assert got[0] == got[1] and 0 < len(got[0]) <= 30 and min(got[0].values()) > 0


def test_the_matched_mix_stays_near_the_market_and_leans_to_the_view():
    p, view = _panel(), np.random.default_rng(1).normal(size=90)
    rule = long_only.Rule(way="matched", names=60)
    got = long_only.choose(p, 400, np.arange(90), view, {}, rule)
    assert abs(sum(got.values()) - 1) < 0.02 and max(got.values()) <= rule.most + 1e-9 and len(got) <= 60
    assert sum(w * view[c] for c, w in got.items()) > 0.3
    assert long_only.choose(p, 400, np.arange(90), 0 * view, {}, rule) == {}


def test_a_held_name_stays_until_it_falls_out_of_the_buffer():
    p, rule = _panel(), long_only.Rule(names=30)
    first = long_only.choose(p, 400, np.arange(90), -np.arange(90.0), {}, rule)
    shifted = -np.arange(90.0)
    shifted[25:30] = -40.0  # still inside 45, no longer inside 30
    again = long_only.choose(p, 400, np.arange(90), shifted, first, rule)
    assert set(first) == set(range(30)) == set(again)


def test_trading_costs_and_overnight_moves_are_counted():
    p = _panel()
    c = p.filled
    free, paid = (long_only.follow(p, [(400, {0: 1.0})], 402, 10_000.0, slip) for slip in (0.0, 0.01))
    q = free.shares[0][0]
    assert free.pnl[0] == pytest.approx(q * (c[400, 0] - p.open[400, 0])) and free.pnl[1] == pytest.approx(q * (c[401, 0] - c[400, 0]))
    assert free.pnl[0] - paid.pnl[0] == pytest.approx(0.01 * q * p.open[400, 0])


def test_a_company_that_is_bought_out_leaves_the_book_and_is_not_bought_again():
    p = _panel()
    for x in (p.open, p.high, p.low, p.close, p.volume):
        x[398:, 0] = np.nan
    p = breadth.Panel(p.calendar, p.symbols, p.open, p.high, p.low, p.close, p.volume, price_floor=p.close)
    got = long_only.follow(p, [(396, {0: 0.5, 1: 0.5}), (401, {1: 1.0})], 403, 10_000.0, 0.0)
    assert set(got.shares[0]) == {0, 1} and set(got.shares[1]) == {1}
    assert 0 not in long_only.choose(p, 401, np.arange(90), -np.arange(90.0), {}, long_only.Rule(names=30))


def test_a_purchase_waits_a_day_when_the_account_is_down_by_its_limit():
    p, plan = _panel(), [(400, {0: 1.0}), (405, {1: 1.0})]
    rest = np.zeros(12)
    free = long_only.follow(p, plan, 412, 1_000.0, 0.0, rest)
    rest[5] = -2 * long_only.STOP
    late = long_only.follow(p, plan, 412, 1_000.0, 0.0, rest)
    assert free.traded[5] > late.traded[5] > 0 == free.traded[6]        # the sale goes through, the purchase waits
    assert late.traded[6] == late.shares[1][1] * p.open[406, 1] and set(late.shares[1]) == {1}


@pytest.fixture(scope="module")
def weeks():
    """Two weeks of a synthetic portfolio through the real daemon and by the research calculation."""
    p = _panel(names=30)
    rng = np.random.default_rng(5)
    held = [(t, {int(c): 1 / 8 for c in rng.choice(30, 8, replace=False)}) for t in (405, 410)]
    price = {"SPY": 400.0, "TLT": 90.0, "BIL": 91.5, "SGOV": 100.5, "VTI": 250.0, "ITOT": 100.0}
    funds = {s: [[f"{d}T05:00:00+00:00", x * (1 + (i % 7) / 1e3), x, x, x * (1 + (i % 5) / 1e3), 1e6] for i, d in enumerate(p.calendar)] for s, x in price.items()}
    return p, held, funds


def _chain(weeks, tmp_path):
    p, held, funds = weeks
    return r.chain(p, held, r.Setting(), funds, tmp_path, {}, pieces=1)


def test_the_real_daemon_holds_what_the_research_calculation_holds(weeks, tmp_path):
    got = _chain(weeks, tmp_path)
    assert got["daemon_problems"] == 0, got["examples"]
    assert got["same_holdings"] == 1.0, got["different"]
    assert got["result_gap_pct"] < 1.0 and got["daemon_fills"] > 8


def test_a_wrong_holding_and_a_wrong_cost_are_both_seen(weeks, tmp_path, monkeypatch):
    real = long_only.follow

    def dearer(panel, plan, end, pool, slip, rest):
        return real(panel, plan, end, pool, slip + 0.02, rest)

    monkeypatch.setattr(long_only, "follow", dearer)
    assert _chain(weeks, tmp_path)["result_gap_pct"] > 1.0

    def one_missing(panel, plan, end, pool, slip, rest):
        out = real(panel, plan, end, pool, slip, rest)
        out.shares[-1].pop(next(iter(out.shares[-1])))
        return out

    monkeypatch.setattr(long_only, "follow", one_missing)
    assert _chain(weeks, tmp_path)["same_holdings"] < 1.0


def test_a_company_that_was_bought_out_is_paid_and_cannot_be_bought(weeks, tmp_path):
    """One that is held and one that is wanted end between the two weeks."""
    p, held, funds = weeks
    old, new = next(c for c in held[0][1] if c not in held[1][1]), next(c for c in held[1][1] if c not in held[0][1])
    for x in (p.open, p.high, p.low, p.close, p.volume):
        x[408:, [old, new]] = np.nan
    p = breadth.Panel(p.calendar, p.symbols, p.open, p.high, p.low, p.close, p.volume, price_floor=p.close)
    got = _chain((p, held, funds), tmp_path)
    assert got["daemon_problems"] == 0, got["examples"]
    assert got["same_holdings"] == 1.0, got["different"]
    assert got["result_gap_pct"] < 1.0


def test_a_day_without_a_price_of_the_funds_is_an_error(weeks):
    p, _, funds = weeks
    with pytest.raises(KeyError):
        r._rest({s: b[:300] for s, b in funds.items()}, p.calendar[290:310])


def test_the_price_rule_reads_the_price_of_the_day():
    p = _panel(names=3)
    p.price_floor = np.tile([600.0, 100.0, 4.0], (len(p.calendar), 1))   # the first split afterwards, the last merged its shares
    assert list(long_only.allowed(p, 400, np.arange(3), long_only.Rule())) == [False, True, False]


def test_a_lead_that_is_only_more_market_risk_is_none():
    market = np.random.default_rng(0).normal(0.001, 0.01, 500)
    book = long_only.Held(0, 1.5 * market * 1000, np.full(500, 1000.0), [], np.zeros(500))
    left, beta = long_only.beyond(book, market)
    assert long_only.ahead(book, market).mean() > 0.0003 and beta == pytest.approx(1.5) and np.abs(left).max() < 1e-9


def test_a_look_is_written_down_first_and_measures_against_vti(weeks, tmp_path, monkeypatch):
    """The account holds the fund's own moves, so it is ahead of the fund by nothing but whole shares, cost and the first day."""
    p, _, funds = weeks
    way = np.cumprod(1 + np.random.default_rng(9).normal(0, 0.01, len(p.calendar)))
    p = breadth.Panel(p.calendar, p.symbols, *(np.outer(way, np.full(30, 20.0)) for _ in range(4)), p.volume, price_floor=np.full(p.close.shape, 20.0))
    funds["VTI"] = [[b[0], x, x, x, x, 1e6] for b, x in zip(funds["VTI"], 250 * way, strict=True)]
    tables = [(types.SimpleNamespace(panel=p, start=a - 50, end=b, basic=0), a) for a, b in ((100, 240), (260, 410))]
    monkeypatch.setattr(r, "_funds", lambda _: {s: b[60:] for s, b in funds.items()})   # none for the first sessions, which are not judged
    monkeypatch.setattr(r, "plans", lambda t, how: [([(a, {0: 0.5, 1: 0.5})], {"net": np.random.default_rng(1).normal(size=x.end - a)}) for x, a in t])
    got = r.look(tmp_path, [], r.Setting(), 1, tables, tmp_path / "looks.jsonl")
    assert abs(got["annual_pct"]) < 1.5 and "proposer_t" not in got
    assert [json.loads(x)["verdict"] for x in (tmp_path / "looks.jsonl").read_text().splitlines()] == ["OPENED", "DESIGN"]
    monkeypatch.setattr(r, "_funds", lambda _: {s: b[120:] for s, b in funds.items()})
    with pytest.raises(KeyError):
        r.look(tmp_path, [], r.Setting(), 1, tables, tmp_path / "looks.jsonl")
    assert len((tmp_path / "looks.jsonl").read_text().splitlines()) == 2                                 # nothing is spent
