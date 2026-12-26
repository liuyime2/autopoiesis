"""Fund backtests: no look-ahead, honest accounts, tuning scored on unseen years, one confirmation. All prices SYNTHETIC."""
from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

from autopoiesis.research import allocation as al
from autopoiesis.research import prereg
from autopoiesis.research.trials import read_trials

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import strategy_backtest as tool

TREND = {"look": 126, "skip": 21, "best": 2, "filter": True, "weight": "inv_vol"}


def _days(count: int, start: date = date(2010, 1, 1)) -> tuple[date, ...]:
    out = []
    while len(out) < count:
        if start.weekday() < 5:
            out.append(start)
        start += timedelta(days=1)
    return tuple(out)


def _prices(sessions: int = 900, names: int = 4, seed: int = 1, bill: float = 0.0001) -> al.Prices:
    moves = np.random.default_rng(seed).normal(0.0003, 0.01, (sessions, names))
    return al.Prices(_days(sessions), tuple(f"F{i}" for i in range(names)), 100 * np.cumprod(1 + moves, 0), np.full(sessions, bill))


@pytest.mark.parametrize("rule", [TREND, {"look": 252, "best": 0.5}, {"look": 63, "best": 0, "weight": "inv_vol"}])
def test_later_prices_never_change_earlier_returns(rule):
    a, b, cut = _prices(), _prices(), 600
    b.close[cut:] *= np.random.default_rng(9).uniform(0.5, 2, (300, 4))
    x, y = (al.run_rule(p, {"assets": list(p.names), "rule": rule}, 300, 0.001)[0] for p in (a, b))
    assert np.array_equal(x[:cut - 300], y[:cut - 300])
    assert not np.array_equal(x, y)


def test_a_choice_is_shown_nothing_after_its_month_end(monkeypatch):
    p, shown = _prices(), []
    monkeypatch.setattr(al, "rule_weights", lambda close, bill, rule: shown.append((len(close), len(bill))) or np.zeros(4))
    al.run_rule(p, {"assets": list(p.names), "rule": TREND}, 300, 0.001)
    assert len(shown) > 20
    for rows, bills in shown:
        assert rows == bills and p.days[rows - 1].month != p.days[rows].month


def test_a_month_end_choice_trades_a_session_late_and_the_accounts_add_up():
    p = _prices(sessions=60, names=1, bill=0.0002)
    p.close[:] = 100.0
    first = next(i for i in range(1, 60) if p.days[i].month != p.days[i - 1].month)
    p.close[first:] = 110.0  # jumps on the session the trade is made: too late to earn
    p.close[first + 1:] = 121.0  # and again on the next one: earned
    out, turnover, _ = al.simulate(p, lambda i: np.array([0.5]), first, 0.01)
    assert out[0] == pytest.approx(0.0002 - 0.01 * 0.5)
    assert out[1] == pytest.approx(0.5 * 0.10 + 0.5 * 0.0002)
    assert turnover * len(out) / 252 == pytest.approx(0.25, abs=0.02)


def test_fixed_holdings_keep_their_share_beside_the_rule():
    p = _prices()
    first = next(i for i in range(300, 900) if p.days[i].month != p.days[i - 1].month)  # traded at this close
    seen = al.run_rule(p, {"fixed": {"F0": 0.4}, "assets": ["F1", "F2"], "rule": {"look": 63, "best": 0}}, first, 0.0)
    alone = [al.run_rule(p, {"fixed": {n: 1.0}}, first, 0.0)[0] for n in ("F0", "F1", "F2")]
    assert seen[0][1] == pytest.approx(0.4 * alone[0][1] + 0.3 * alone[1][1] + 0.3 * alone[2][1])
    assert seen[2] > 0.99


def test_the_filter_sends_a_falling_fund_to_bills():
    close = np.column_stack([np.linspace(100, 150, 300), np.linspace(100, 60, 300)])
    held = al.rule_weights(close, np.full(300, 0.0001), {"look": 252, "best": 0, "filter": True})
    assert held.tolist() == [0.5, 0.0]


def test_a_fund_without_a_year_of_closes_is_not_held():
    p = _prices()
    p.close[:200, 0] = np.nan
    assert al.rule_weights(p.close[:452], p.bill[:452], {"look": 63, "best": 0})[0] == 0
    assert al.rule_weights(p.close[:453], p.bill[:453], {"look": 63, "best": 0})[0] > 0


def test_the_alpha_test_finds_a_planted_edge_and_seldom_invents_one():
    rng, wrong, found = np.random.default_rng(3), 0, 0
    for _ in range(200):
        market = rng.normal(0.0003, 0.01, 1500)
        noise = 0.8 * market + rng.normal(0, 0.004, 1500)
        wrong += al.market_alpha(noise - 0.0, market, draws=400)["p"] < 0.05
        found += al.market_alpha(noise + 0.0004, market, draws=400)["p"] < 0.05
    assert wrong / 200 < 0.10
    assert found / 200 > 0.90


def test_a_bond_return_is_not_called_skill_once_bonds_are_removed():
    rng = np.random.default_rng(4)
    market, bonds = rng.normal(0.0003, 0.01, 3000), rng.normal(0.0004, 0.003, 3000)
    account = 0.4 * market + 0.5 * bonds + rng.normal(0, 0.0002, 3000)
    assert al.market_alpha(account, market, draws=80)["alpha_pct"] > 2
    assert abs(al.controlled_alpha(account, np.column_stack([market, bonds]))["alpha_pct"]) < 0.3


def test_tuning_only_sees_earlier_years():
    days = _days(1400)
    years = np.array([d.year for d in days])
    rng = np.random.default_rng(5)
    market = rng.normal(0.0003, 0.01, 1400)
    late, early = (market + rng.normal(0, 0.004, 1400) for _ in range(2))
    early[years < 2013] += 0.002
    late[years >= 2013] += 0.02
    column, picks = al.walk_forward(np.column_stack([late, early]), market, years, 2012)
    assert picks[0] == 1 and picks[1] == 1  # 2013 itself is not visible when 2013 is chosen
    assert picks[-1] == 0
    assert len(column) == (years >= 2012).sum()


def _spec(tmp_path: Path, window: str = "design", **plan) -> Path:
    body = {"benchmark": "SPY", "bill": "BILL", "start": "2012-01-02", "end": "2030-01-01", "split": "2013-01-01",
            "tests": {"T": {"assets": ["SPY", "GLD"], "rule": TREND}}, **plan}
    path = tmp_path / f"{window}.spec"
    path.write_text("\n".join([
        "hypothesis: synthetic", "family: synthetic", "instrument: synthetic", "window_start_utc: 2012-01-02T00:00:00Z",
        "window_end_utc: 2014-01-01T00:00:00Z", "rule: r", "primary_metric: alpha", "expected_trades: 1", "ledger_ref: none",
        f"window: {window}", f"plan: {json.dumps(body)}"]) + "\n")
    prereg.register(path, tmp_path / "registry")
    return path


def _files(tmp_path: Path, days: tuple[date, ...]) -> None:
    (tmp_path / "data").mkdir()
    rng = np.random.default_rng(2)
    for name in ("SPY", "GLD"):
        level = 100 * np.cumprod(1 + rng.normal(0.0003, 0.01, len(days)))
        (tmp_path / "data" / f"{name}.csv").write_text("date,value\n" + "".join(f"{d},{v}\n" for d, v in zip(days, level, strict=True)))
    (tmp_path / "data" / "BILL.csv").write_text("date,value\n" + "".join(f"{d},0.0001\n" for d in days))


def _run(tmp_path: Path, phase: str, spec: Path) -> int:
    return tool.main(["--phase", phase, "--spec", str(spec), "--registry", str(tmp_path / "registry"),
                      "--data", str(tmp_path / "data"), "--ledger", str(tmp_path / "ledger.jsonl")])


def test_a_confirmation_opens_once_and_a_changed_spec_is_refused(tmp_path):
    _files(tmp_path, _days(1040))
    spec = _spec(tmp_path, "confirm")
    with pytest.raises(SystemExit, match="declares a confirm window"):
        _run(tmp_path, "dev", spec)
    assert _run(tmp_path, "confirm", spec) == 0
    assert read_trials(tmp_path / "ledger.jsonl")[0]["verdict"] == "OPENED"
    with pytest.raises(SystemExit, match="not read twice"):
        _run(tmp_path, "confirm", spec)
    spec.write_text(spec.read_text().replace("synthetic", "other", 1))
    with pytest.raises(ValueError, match="unverified research spec"):
        _run(tmp_path, "confirm", spec)


def test_a_confirmation_that_crashes_is_still_used_up(tmp_path):
    spec = _spec(tmp_path, "confirm")
    with pytest.raises(FileNotFoundError):
        _run(tmp_path, "confirm", spec)
    with pytest.raises(SystemExit, match="not read twice"):
        _run(tmp_path, "confirm", spec)


def test_prices_after_the_last_day_are_not_read(tmp_path, monkeypatch):
    _files(tmp_path, _days(1040))
    monkeypatch.setattr(tool, "LAST_DAY", date(2013, 6, 28))
    assert _run(tmp_path, "dev", _spec(tmp_path)) == 0
    assert read_trials(tmp_path / "ledger.jsonl")[-1]["to"] == "2013-06-28"


def test_every_earlier_test_counts_against_a_new_one(tmp_path):
    result = {"p": 0.02, "alpha_pct": 3.0, "halves_pct": [1.0, 1.0]}
    assert tool.verdicts({"T": result}, [])["T"][1] == "PASS"
    assert tool.verdicts({"T": result}, [{"p": 0.5}] * 5)["T"] == (pytest.approx(0.12), "NO")
    assert tool.verdicts({"T": {**result, "halves_pct": [4.0, -0.1]}}, [])["T"][1] == "NO"


def test_a_walk_mixes_the_parts_of_an_account(tmp_path):
    _files(tmp_path, _days(1040))
    parts = [{"share": 0.4, "candidates": [{"fixed": {"SPY": 1.0}}, {"fixed": {"GLD": 1.0}}]},
             {"share": 0.6, "candidates": [{"fixed": {}, "label": "bills"},
                                           {"assets": ["GLD"], "grid": {"look": [63, 126], "best": [0], "filter": [True]}}]}]
    spec = _spec(tmp_path, split="2013-06-28", tests={"A": {"parts": parts, "first_year": 2013}})
    assert _run(tmp_path, "walk", spec) == 0
    row = read_trials(tmp_path / "ledger.jsonl")[-1]
    assert row["settings"] == 6 and row["from"].startswith("2013-01")


def test_a_window_with_an_empty_half_is_refused(tmp_path):
    _files(tmp_path, _days(1040))
    with pytest.raises(ValueError, match="split"):
        _run(tmp_path, "dev", _spec(tmp_path, split="2011-01-03"))
