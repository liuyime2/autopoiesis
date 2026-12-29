"""The v6 forward basket follows a validated targets file inside a capped pool, or holds.

All fixtures are synthetic. Usage: pytest tests/autopoiesis/test_basket.py -q
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from autopoiesis import basket as b
from autopoiesis.config import AgentConfig
from autopoiesis.models import AccountSnapshot, DataSnapshot, OpenOrderSnapshot, PositionSnapshot

TODAY = date(2026, 11, 30)
NOW = datetime(2026, 11, 30, 15, tzinfo=timezone.utc)  # 10:00 New York


def _write(directory: Path, effective: date, symbols, edit: dict | None = None) -> Path:
    body = {"strategy_id": b.BASKET_STRATEGY_ID, "effective": effective.isoformat(), "symbols": list(symbols)}
    body["sha256"] = b.body_sha256(body)
    body.update(edit or {})  # after the digest: an edited file
    path = directory / f"targets-{effective.isoformat()}.json"
    path.write_text(json.dumps(body))
    return path


def _snap(symbol: str, *, price: float = 100.0, held: float = 0, market_open: bool = True, orders=()) -> DataSnapshot:
    positions = (PositionSnapshot(symbol=symbol, quantity=held, market_value=held * price),) if held else ()
    return DataSnapshot(
        symbol=symbol, timestamp=NOW, market_open=market_open, last_price=price, source="alpaca",
        account=AccountSnapshot(equity=100_000, cash=50_000, buying_power=50_000, portfolio_value=100_000, daily_loss=0),
        positions=positions, open_orders=tuple(orders),
    )


def _basket(directory: Path, pool: float = 30_000.0, **kw) -> b.BasketSleeve:
    return b.BasketSleeve(pool=pool, targets_dir=directory, clock=lambda: NOW, **kw)


def test_a_new_name_is_bought_to_its_equal_share_of_the_pool(tmp_path):
    _write(tmp_path, TODAY, ["AAA", "BBB", "CCC"])
    d = _basket(tmp_path).plan(_snap("AAA", price=100.0))
    assert d is not None and (d.action, d.quantity, d.strategy_id) == ("BUY", 100, b.BASKET_STRATEGY_ID)


def test_a_name_inside_the_band_is_left_and_one_outside_is_resized(tmp_path):
    _write(tmp_path, TODAY, ["AAA", "BBB"])  # $15,000 each at $100 = 150 shares, band $3,750
    s = _basket(tmp_path)
    assert s.plan(_snap("AAA", held=130)) is None
    d = s.plan(_snap("AAA", held=100))
    assert d is not None and (d.action, d.quantity) == ("BUY", 50)


def test_a_name_an_earlier_file_held_is_sold_in_full(tmp_path):
    _write(tmp_path, date(2026, 11, 23), ["AAA", "OLD"])
    _write(tmp_path, TODAY, ["AAA", "NEW"])
    s = _basket(tmp_path)
    d = s.plan(_snap("OLD", held=37))
    assert d is not None and (d.action, d.quantity) == ("SELL", 37)
    assert s.plan(_snap("OLD", held=0)) is None and s.owns("OLD")  # still owned, so held exclusively


def _names(n: int) -> list[str]:
    return [chr(65 + i // 26) + chr(65 + i % 26) + "X" for i in range(n)]  # AAX, ABX, ...


def test_shares_round_to_the_nearest_whole_share(tmp_path):
    _write(tmp_path, TODAY, _names(50))  # $600 a name
    d = _basket(tmp_path).plan(_snap("ABX", price=900.0))
    assert d is not None and d.quantity == 1  # round(0.67) - a floor would hold none


@pytest.mark.parametrize("problem", ["edited", "wrong_id", "too_many", "future", "stale"])
def test_an_unusable_newest_file_means_no_trade_and_no_fallback(tmp_path, problem):
    _write(tmp_path, date(2026, 11, 23), ["AAA"])  # a good older file is not traded in its place
    if problem == "edited":
        _write(tmp_path, TODAY, ["AAA"], edit={"symbols": ["ZZZ"]})
    elif problem == "wrong_id":
        p = _write(tmp_path, TODAY, ["AAA"])
        body = json.loads(p.read_text()) | {"strategy_id": "other"}
        body["sha256"] = b.body_sha256(body)
        p.write_text(json.dumps(body))
    elif problem == "too_many":
        _write(tmp_path, TODAY, _names(b.MAX_TARGETS + 1))
    elif problem == "future":
        for p in tmp_path.glob("*.json"):
            p.unlink()
        _write(tmp_path, date(2026, 12, 7), ["AAA"])
    else:
        for p in tmp_path.glob("*.json"):
            p.unlink()
        _write(tmp_path, date(2026, 11, 13), ["AAA"])
    s = _basket(tmp_path)
    assert s.plan(_snap("AAA")) is None
    assert s.state.current is None and s.state.problem


def test_excluded_symbols_are_dropped_from_the_targets(tmp_path):
    _write(tmp_path, TODAY, ["SPY", "AAA"])
    s = _basket(tmp_path, excluded={"spy"})
    assert s.plan(_snap("SPY")) is None and not s.owns("SPY")
    d = s.plan(_snap("AAA"))
    assert d is not None and d.quantity == 300  # the whole pool over the one name left


def test_closed_market_and_resting_orders_are_left_alone(tmp_path):
    _write(tmp_path, TODAY, ["AAA"])
    s = _basket(tmp_path)
    assert s.plan(_snap("AAA", market_open=False)) is None
    order = OpenOrderSnapshot(order_id="o1", symbol="AAA", side="buy", quantity=1, status="new")
    assert s.plan(_snap("AAA", orders=[order])) is None


def test_the_pool_is_capped_in_code_and_off_by_default():
    with pytest.raises(ValueError):
        b.BasketSleeve(pool=b.BASKET_POOL_CAP + 1, targets_dir=Path("."))
    assert AgentConfig.from_env({}).basket_enabled is False
    assert AgentConfig.from_env({"AUTOPOIESIS_BASKET_POOL": "30000"}).basket_enabled
    with pytest.raises(ValueError):
        AgentConfig.from_env({"AUTOPOIESIS_BASKET_POOL": "30001"})


def test_every_decision_carries_provenance_the_verifier_accepts(tmp_path):
    from autopoiesis.learning_evidence import valid_provenance

    _write(tmp_path, TODAY, ["AAA", "BBB"])
    s = _basket(tmp_path)
    for d in (s.plan(_snap("AAA")), s.hold(_snap("BBB"))):
        p = valid_provenance(d.strategy_provenance)
        assert p is not None and p.strategy_id == d.strategy_id and d.symbol in p.universe


def test_rounds_add_unheld_targets_early_and_hold_owned_names_back_later(tmp_path):
    _write(tmp_path, TODAY, ["AAA", "BBB"])
    s = _basket(tmp_path)
    assert b.round_symbols(["SPY", "AAA"], s, 0) == ["SPY", "AAA", "BBB"]
    assert b.round_symbols(["SPY", "AAA", "NVDA"], s, b.BASKET_ROUNDS_PER_DAY) == ["SPY", "NVDA"]


def test_a_name_whose_trade_did_not_go_through_is_asked_again_every_half_hour(tmp_path):
    """Found by the rehearsal, 2026-12-28: a fund refused in the opening rounds was not looked at again that day."""
    _write(tmp_path, TODAY, ["AAA", "BBB"])
    s = _basket(tmp_path)
    assert s.plan(_snap("AAA")).action == "BUY"            # sent, and refused or never filled
    assert s.plan(_snap("BBB", held=150)) is None          # already at its target
    assert b.round_symbols(["SPY", "BBB"], s, b.RETRY_EVERY) == ["SPY", "AAA"]
    assert b.round_symbols(["SPY", "BBB"], s, b.RETRY_EVERY + 1) == ["SPY"]
    assert s.plan(_snap("AAA", held=150)) is None
    assert b.round_symbols(["SPY", "AAA", "BBB"], s, b.RETRY_EVERY) == ["SPY"]


def test_the_loop_routes_owned_names_to_the_basket_and_the_gate_admits_it(tmp_path):
    from test_loop import FakeDataGateway, FakeDecisionEngine, FakeExecutor, FakeGuardian, FakeJournal

    from autopoiesis.daemon import AgentDaemon
    from autopoiesis.loop import TradingLoop

    _write(tmp_path, TODAY, ["AAA"])

    class Gateway(FakeDataGateway):
        def snapshot(self, symbol):
            return _snap(symbol)

    class Journal(FakeJournal):
        def read_events(self, event_type=None, limit=None, *, since=None):
            return []  # nothing in flight

        def read_all(self, *, since=None):
            return []

    loop = TradingLoop(data_gateway=Gateway(), decision_engine=FakeDecisionEngine(), guardian=FakeGuardian(),
                       executor=FakeExecutor(), journal=Journal(), mode="paper")
    gate = AgentDaemon._screen_passed.__get__(type("D", (), {"loop": loop, "_screen_verdicts": {}})())
    assert gate(b.BASKET_STRATEGY_ID) is False  # not configured: no exception
    loop.basket = _basket(tmp_path)
    loop.accumulation_allowed = gate
    record = loop.run_once("AAA")
    assert record.decision.strategy_id == b.BASKET_STRATEGY_ID and record.decision.action == "BUY"
    assert "has not passed the screen" not in record.decision.rationale
    other = loop.run_once("ZZZ")  # not owned: the ordinary engine decides
    assert other.decision.strategy_id != b.BASKET_STRATEGY_ID


def test_v7_strategy_id_and_custom_weights_are_supported_and_validated(tmp_path):
    body = {
        "strategy_id": b.V7_BASKET_STRATEGY_ID,
        "effective": TODAY.isoformat(),
        "symbols": ["SPY", "AAA", "BBB"],
        "weights": {"SPY": 0.2, "AAA": 0.5, "BBB": 0.3},
    }
    body["sha256"] = b.body_sha256(body)
    (tmp_path / f"targets-{TODAY.isoformat()}.json").write_text(json.dumps(body))

    sleeve = _basket(tmp_path, excluded={"SPY"}, strategy_id=b.V7_BASKET_STRATEGY_ID)
    d = sleeve.plan(_snap("AAA", price=100.0))
    # Excluded SPY renormalizes AAA=0.5/(0.5+0.3)=0.625 -> $18,750 -> 188 shares
    assert d is not None and (d.action, d.quantity, d.strategy_id) == ("BUY", 188, b.V7_BASKET_STRATEGY_ID)
    assert sleeve.plan(_snap("SPY")) is None

    cfg = AgentConfig.from_env({"AUTOPOIESIS_BASKET_STRATEGY": b.V7_BASKET_STRATEGY_ID})
    assert cfg.basket_strategy_id == b.V7_BASKET_STRATEGY_ID
    with pytest.raises(ValueError):
        AgentConfig.from_env({"AUTOPOIESIS_BASKET_STRATEGY": "unknown"})


def test_v7_handoff_liquidates_dropped_names_from_prior_v6_file(tmp_path):
    _write(tmp_path, date(2026, 11, 25), ["AAA", "OLDV"])
    body = {"strategy_id": b.V7_BASKET_STRATEGY_ID, "effective": TODAY.isoformat(), "symbols": ["AAA", "NEWV"]}
    body["sha256"] = b.body_sha256(body)
    (tmp_path / f"targets-{TODAY.isoformat()}.json").write_text(json.dumps(body))

    sleeve = _basket(tmp_path, strategy_id=b.V7_BASKET_STRATEGY_ID)
    sell = sleeve.plan(_snap("OLDV", held=12))
    assert sell is not None and (sell.action, sell.quantity, sell.strategy_id) == ("SELL", 12, b.V7_BASKET_STRATEGY_ID)


# --- index-total-market: two index funds in place of selected stocks (synthetic holdings and prices) ---


def _handoff(tmp_path, old=("AAA", "BBB")) -> b.BasketSleeve:
    """Last week's v7 names, then a file from the index strategy."""
    last_week = _write(tmp_path, date(2026, 11, 23), list(old))
    body = json.loads(last_week.read_text()) | {"strategy_id": b.V7_BASKET_STRATEGY_ID}
    body["sha256"] = b.body_sha256(body)
    last_week.write_text(json.dumps(body))
    body = {"strategy_id": b.INDEX_STRATEGY_ID, "effective": TODAY.isoformat(), "symbols": list(b.INDEX_FUNDS)}
    body["sha256"] = b.body_sha256(body)
    (tmp_path / f"targets-{TODAY.isoformat()}.json").write_text(json.dumps(body))
    s = _basket(tmp_path, strategy_id=b.INDEX_STRATEGY_ID)
    s.refresh()
    return s


def test_the_index_strategy_buys_each_fund_within_the_existing_limits_and_sells_every_old_name(tmp_path):
    from autopoiesis.guardian import Guardian

    s = _handoff(tmp_path)
    guardian = Guardian(
        allowlist={"SPY"}, max_position_value=25_000, max_daily_loss=500, max_trades_per_day=100,
        max_total_exposure=105_000, universe="tradable", tradable=frozenset({*b.INDEX_FUNDS, "AAA", "BBB"}),
        bills={"BIL", "SGOV"}, max_non_bill_exposure=71_000,
    )
    assert s.state.problem is None and set(b.INDEX_FUNDS) == {"VTI", "ITOT"}
    for fund in b.INDEX_FUNDS:
        snap = _snap(fund, price=300.0)
        d = s.plan(snap)
        assert d is not None and (d.action, d.quantity, d.strategy_id) == ("BUY", 50, b.INDEX_STRATEGY_ID)
        assert guardian.review(d, snap, trades_today=0, now=NOW, agent_position_quantity=0).approved
    for old, held in (("AAA", 7), ("BBB", 12)):
        d = s.plan(_snap(old, held=held))
        assert d is not None and (d.action, d.quantity) == ("SELL", held)


@pytest.mark.parametrize(("held", "action"), [(40, None), (62, None), (36, "BUY"), (64, "SELL")])
def test_an_index_fund_is_left_alone_until_it_drifts_a_quarter(tmp_path, held, action):
    d = _handoff(tmp_path).plan(_snap("VTI", price=300.0, held=held))  # target 50 shares, band 12.5
    assert (d.action if d else None) == action


def test_a_v7_file_does_not_trade_under_the_index_setting(tmp_path):
    _handoff(tmp_path)
    (tmp_path / f"targets-{TODAY.isoformat()}.json").unlink()
    s = _basket(tmp_path, strategy_id=b.INDEX_STRATEGY_ID)
    assert s.plan(_snap("AAA", held=7)) is None and s.plan(_snap("VTI")) is None
    assert s.state.problem and "strategy_id" in s.state.problem


def test_the_index_strategy_can_be_named_in_the_settings():
    c = AgentConfig.from_env({"AUTOPOIESIS_BASKET_POOL": "30000", "AUTOPOIESIS_BASKET_STRATEGY": "index-total-market"})
    assert c.basket_strategy_id == b.INDEX_STRATEGY_ID
