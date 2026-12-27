"""Idle cash goes into T-bill ETFs, and the room made for them cannot become stock or a loan.

All fixtures are synthetic. Usage: pytest tests/autopoiesis/test_bills.py -q
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from autopoiesis.bills import BILLS_STRATEGY_ID, BillSleeve
from autopoiesis.config import AgentConfig
from autopoiesis.guardian import Guardian
from autopoiesis.models import (
    AccountSnapshot,
    DataSnapshot,
    OpenOrderSnapshot,
    PositionSnapshot,
    TradeDecision,
)

NOW = datetime(2026, 12, 28, 15, tzinfo=timezone.utc)


def _snapshot(symbol="BIL", *, cash=26_800.0, price=100.0, held=None, orders=(), market_open=True, now=NOW):
    held = {"BIL": 190, "TLT": 200, "XYZ": 377} if held is None else held  # $19,000, $20,000, $37,700
    return DataSnapshot(
        symbol=symbol, timestamp=now, market_open=market_open, last_price=price, source="alpaca",
        quote_time=now, price_time=now,
        account=AccountSnapshot(equity=103_500, cash=cash, buying_power=2 * max(cash, 0) + 50_000,
                                portfolio_value=103_500, daily_loss=0),
        positions=tuple(PositionSnapshot(symbol=s, quantity=q, market_value=q * 100.0) for s, q in held.items()),
        open_orders=tuple(OpenOrderSnapshot(symbol=s, side=side, quantity=1, status="new") for s, side in orders),
    )


def _bills(**kwargs) -> BillSleeve:
    return BillSleeve(**{"symbols": ("BIL", "SGOV"), "reserve": 5_000, "max_position_value": 25_000,
                         "max_total_exposure": 105_000, **kwargs})


def _guardian(**kwargs) -> Guardian:
    return Guardian(**{"allowlist": {"BIL", "SGOV", "XYZ", "ABC"}, "max_position_value": 60_000, "max_daily_loss": 500,
                       "max_total_exposure": 105_000, "universe": "account", "bills": {"BIL", "SGOV"},
                       "max_non_bill_exposure": 71_000, **kwargs})


def _review(decision, snapshot, guardian=None):
    held = sum(p.quantity for p in snapshot.positions if p.symbol == decision.symbol)
    return (guardian or _guardian()).review(decision, snapshot, now=snapshot.timestamp, agent_position_quantity=held)


def _buy(symbol, quantity):
    return TradeDecision(symbol=symbol, action="BUY", quantity=quantity, confidence=0.8, rationale="t", strategy_id="x")


def test_spare_cash_fills_both_funds_to_their_caps_and_leaves_the_reserve():
    bills, held, cash = _bills(), {"BIL": 190, "TLT": 200, "XYZ": 377}, 26_800.0
    for symbol in ("BIL", "SGOV", "BIL", "SGOV"):
        snapshot = _snapshot(symbol, cash=cash, held=held)
        decision = bills.plan(snapshot)
        if decision.action == "BUY":
            assert _review(decision, snapshot).approved
            held[symbol] = held.get(symbol, 0) + decision.quantity
            cash -= decision.quantity * 100
    assert held == {"BIL": 250, "SGOV": 158, "TLT": 200, "XYZ": 377}
    assert cash == 5_000


def test_it_buys_no_more_than_the_total_limit_leaves():
    decision = _bills(max_total_exposure=78_700).plan(_snapshot())  # $76,700 is held
    assert (decision.action, decision.quantity) == ("BUY", 20)


@pytest.mark.parametrize("change", [
    {"market_open": False}, {"cash": 5_900}, {"cash": 3_000}, {"orders": (("XYZ", "BUY"),)}, {"orders": (("SGOV", "BUY"),)},
])
def test_it_holds_when_closed_near_the_reserve_or_while_an_order_is_resting(change):
    assert _bills().plan(_snapshot(**change)).action == "HOLD"


def test_low_or_negative_cash_sells_back_to_the_reserve_and_never_more_than_is_held():
    decision = _bills().plan(_snapshot(cash=-1_000))
    assert (decision.action, decision.quantity) == ("SELL", 60)
    decision = _bills().plan(_snapshot(cash=-1_000, held={"BIL": 7}))
    assert (decision.action, decision.quantity) == ("SELL", 7)
    assert _bills().plan(_snapshot("SGOV", cash=-1_000)).action == "HOLD"


def test_a_buy_that_lacks_only_cash_is_refused_and_bills_are_sold_for_it():
    bills, snapshot = _bills(), _snapshot("ABC", cash=5_000)
    order = _buy("ABC", 80)
    refused = _review(order, snapshot)
    assert not refused.approved and "more cash" in refused.reason  # buying power alone would allow it
    bills.note(order, snapshot, refused)
    decision = bills.plan(_snapshot(cash=5_000))
    assert (decision.action, decision.quantity) == ("SELL", 80)
    # It is still owed the next morning, before the symbol is looked at again: the sale may have filled
    # too late to be used. Five days later, or once the order goes through, nothing is owed.
    assert bills.plan(_snapshot(cash=13_000, now=NOW + timedelta(days=1))).action == "HOLD"
    assert bills.plan(_snapshot(cash=5_000, now=NOW + timedelta(days=5))).action == "HOLD"
    paid = _snapshot("ABC", cash=13_000)
    bills.note(order, paid, _review(order, paid))
    assert bills.plan(_snapshot(cash=5_000)).action == "HOLD"


def test_a_buy_refused_by_a_limit_does_not_sell_bills():
    bills, snapshot = _bills(), _snapshot("ABC", cash=5_000)
    order = _buy("ABC", 200)  # $57,700 + $20,000 is over the cap on everything but bills
    refused = _review(order, snapshot)
    assert not refused.approved and "other than T-bill" in refused.reason
    bills.note(order, snapshot, refused)
    assert bills.plan(_snapshot(cash=5_000)).action == "HOLD"


def test_the_wider_total_limit_is_open_to_bills_and_not_to_anything_else():
    held = {"BIL": 100, "XYZ": 700}  # $70,000 outside bills
    assert _review(_buy("ABC", 10), _snapshot("ABC", held=held)).approved
    assert not _review(_buy("ABC", 11), _snapshot("ABC", held=held)).approved
    assert _review(_buy("BIL", 200), _snapshot(held=held)).approved
    assert not _review(_buy("BIL", 251), _snapshot(held=held)).approved  # over the total limit


def test_a_guardian_told_about_bills_must_be_told_the_other_cap():
    with pytest.raises(ValueError):
        _guardian(max_non_bill_exposure=None)


def test_settings_are_off_by_default_and_refuse_other_symbols_or_a_missing_cap():
    assert AgentConfig.from_env({}).bill_symbols == ()
    on = AgentConfig.from_env({"AUTOPOIESIS_BILL_SYMBOLS": "bil, SGOV", "AUTOPOIESIS_MAX_NON_BILL_EXPOSURE": "71000"})
    assert (on.bill_symbols, on.bill_reserve, on.max_non_bill_exposure) == (("BIL", "SGOV"), 5_000, 71_000)
    for bad in ({"AUTOPOIESIS_BILL_SYMBOLS": "BIL"},
                {"AUTOPOIESIS_BILL_SYMBOLS": "BIL,TLT", "AUTOPOIESIS_MAX_NON_BILL_EXPOSURE": "71000"}):
        with pytest.raises(ValueError):
            AgentConfig.from_env(bad)
    with pytest.raises(ValueError):
        _bills(symbols=("TLT",))


def test_the_loop_asks_it_first_for_its_symbols_and_the_gate_admits_only_it():
    from test_loop import FakeDataGateway, FakeDecisionEngine, FakeExecutor, FakeJournal

    from autopoiesis.daemon import AgentDaemon
    from autopoiesis.loop import TradingLoop

    class Gateway(FakeDataGateway):
        cash = 26_800.0

        def snapshot(self, symbol):
            return _snapshot(symbol, cash=self.cash)

    class Journal(FakeJournal):
        def read_events(self, since=None):
            return []

        def read_all(self, since=None):
            return []

    class WantsABC(FakeDecisionEngine):
        def decide_snapshot(self, snapshot):
            return _buy(snapshot.symbol, 80)

    gateway = Gateway()

    loop = TradingLoop(data_gateway=gateway, decision_engine=WantsABC(), guardian=_guardian(),
                       executor=FakeExecutor(), journal=Journal(), mode="paper", manage_account=True, now=lambda: NOW)
    gate = AgentDaemon._screen_passed.__get__(type("D", (), {"loop": loop, "_screen_verdicts": {}})())
    assert gate(BILLS_STRATEGY_ID) is False
    loop.bills, loop.accumulation_allowed = _bills(), gate
    record = loop.run_once("BIL")
    assert (record.decision.strategy_id, record.decision.action, record.decision.quantity) == (BILLS_STRATEGY_ID, "BUY", 60)
    assert record.guardian.approved
    assert gate("some-other-strategy") is False

    # An order that lacks only cash is refused, and the next look at a fund sells for it.
    gateway.cash, loop.accumulation_allowed = 5_000.0, None
    assert not loop.run_once("ABC").guardian.approved
    record = loop.run_once("BIL")
    assert (record.decision.action, record.decision.quantity, record.guardian.approved) == ("SELL", 80, True)


def test_both_funds_are_looked_at_every_round():
    from autopoiesis.daemon import AgentDaemon

    config = AgentConfig.from_env({"AUTOPOIESIS_BILL_SYMBOLS": "BIL,SGOV", "AUTOPOIESIS_MAX_NON_BILL_EXPOSURE": "71000",
                                   "AUTOPOIESIS_SYMBOLS": "SPY,BIL"})
    daemon = type("D", (), {"config": config, "loop": None, "_served_symbols": lambda self: []})()
    assert AgentDaemon._base_round_symbols(daemon) == ["SPY", "BIL", "SGOV"]


def test_bills_that_fill_the_total_limit_make_room_for_a_buy():
    """2026-12-27 simulation: with $49,900 in bills a $15,000 fund was refused by the total limit every day."""
    bills, held = _bills(), {"BIL": 250, "SGOV": 249, "TLT": 200, "XYZ": 240}  # $93,900
    snapshot = _snapshot("ABC", cash=9_800, held=held)
    order = _buy("ABC", 150)
    refused = _review(order, snapshot)
    assert not refused.approved and refused.reason.startswith("agent exposure")
    bills.note(order, snapshot, refused)
    sale = bills.plan(_snapshot(cash=9_800, held=held))
    assert (sale.action, sale.quantity) == ("SELL", 102)  # the $15,000 it needs and the reserve, less the $9,800 there is
    held["BIL"] -= sale.quantity
    assert _review(order, _snapshot("ABC", cash=20_000, held=held)).approved


def test_the_sale_is_as_large_as_the_total_limit_needs_when_cash_is_plentiful():
    bills, held = _bills(), {"BIL": 250, "SGOV": 250, "TLT": 200, "XYZ": 300}  # $100,000
    snapshot = _snapshot("ABC", cash=30_000, held=held)
    order = _buy("ABC", 150)
    bills.note(order, snapshot, _review(order, snapshot))
    sale = bills.plan(_snapshot(cash=30_000, held=held))
    assert (sale.action, sale.quantity) == ("SELL", 100)


def test_a_refused_short_sells_no_bills():
    bills, held = _bills(), {"BIL": 250, "SGOV": 250, "TLT": 200, "XYZ": 300}
    snapshot = _snapshot("ABC", cash=5_000, held=held)
    order = _buy("ABC", 60).model_copy(update={"action": "SHORT"})
    refused = _review(order, snapshot, _guardian(shorts="paper"))
    assert not refused.approved and refused.reason.startswith("agent exposure")
    bills.note(order, snapshot, refused)
    assert bills.plan(_snapshot(cash=5_000, held=held)).action == "HOLD"


def test_a_second_buy_waits_until_the_first_has_filled():
    """2026-12-27 simulation: two $15,000 buys, each checked against the same $24,800, left cash at -$5,171."""
    order = _buy("ABC", 10)
    waiting = _review(order, _snapshot("ABC", orders=(("XYZ", "BUY"),)))
    assert not waiting.approved and "resting" in waiting.reason
    assert _review(order, _snapshot("ABC", orders=(("XYZ", "SELL"),))).approved
    sale = order.model_copy(update={"symbol": "XYZ", "action": "SELL"})
    assert _review(sale, _snapshot("XYZ", orders=(("ABC", "BUY"),))).approved
