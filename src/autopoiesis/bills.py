"""Idle cash held in T-bill ETFs, the account holder's third exception to the screen rule.

About a quarter of the account sat in cash that earns nothing. This buys BIL and SGOV with what is
left above a reserve and sells them when other orders need cash. It is interest, not a forecast,
and it is reported as interest.

Bounds: only the symbols in `BILL_SYMBOLS`; each position at most the smaller of `BILL_CAP` and the
account's own position limit; a reserve stays in cash; nothing is bought while any order is resting,
because its cash is not yet spent; a sale is never larger than the holding. The Guardian checks
every order like any other, and while this is on it also caps everything that is not a T-bill ETF
and refuses a buy larger than the cash in the account, so the wider total limit cannot become more
stock or a margin loan.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import date
from typing import Literal
from zoneinfo import ZoneInfo

from autopoiesis.guardian import CASH_SHORT
from autopoiesis.learning_evidence import capture_behavior
from autopoiesis.models import DataSnapshot, GuardianResult, TradeDecision

BILLS_STRATEGY_ID = "idle-cash-bills"
#: Both hold US Treasury bills only: maturities of 1 to 3 months (BIL) and 0 to 3 months (SGOV).
BILL_SYMBOLS = frozenset({"BIL", "SGOV"})
BILL_CAP = 25_000.0
CONFIDENCE = 0.8
NEW_YORK = ZoneInfo("America/New_York")


class BillSleeve:
    def __init__(
        self, *, symbols: Sequence[str], reserve: float, max_position_value: float,
        max_total_exposure: float, band: float = 1_000.0,
    ):
        self.symbols = tuple(s.upper() for s in symbols)
        if not self.symbols or not set(self.symbols) <= BILL_SYMBOLS:
            raise ValueError(f"T-bill symbols must be among {sorted(BILL_SYMBOLS)}, got {list(symbols)}")
        if reserve < 2 * band:
            raise ValueError(f"the cash reserve must be at least {2 * band:.0f}, got {reserve}")
        self.reserve = reserve
        self.cap = min(BILL_CAP, max_position_value)
        self.max_total_exposure = max_total_exposure
        #: The smallest amount worth a trade.
        self.band = band
        #: Buys that needed more cash than there was: symbol -> (New York day, dollars).
        self._wanted: dict[str, tuple[date, float]] = {}
        self.provenance = capture_behavior(
            BILLS_STRATEGY_ID, "IDLE_CASH_BILLS", self.symbols,
            {"reserve": reserve, "cap": self.cap, "band": band}, self.cap * len(self.symbols),
        )

    def owns(self, symbol: str) -> bool:
        return symbol.upper() in self.symbols

    def note(self, decision: TradeDecision, snapshot: DataSnapshot, review: GuardianResult) -> None:
        """Remember a buy the Guardian refused only for want of cash, so that bills are sold for it;
        forget it once the symbol no longer asks. A symbol not looked at again is forgotten the next
        day. A buy refused for any other reason sells nothing: the cash would not get it through."""
        if not review.approved and review.reason.startswith(CASH_SHORT) and not self.owns(decision.symbol):
            self._wanted[decision.symbol] = (self._day(snapshot), decision.quantity * snapshot.last_price)
        else:
            self._wanted.pop(decision.symbol, None)

    @staticmethod
    def _day(snapshot: DataSnapshot) -> date:
        return snapshot.timestamp.astimezone(NEW_YORK).date()

    def plan(self, snapshot: DataSnapshot) -> TradeDecision:
        """The order for this T-bill ETF: buy with spare cash, sell for missing cash, or HOLD."""
        symbol, price = snapshot.symbol.upper(), snapshot.last_price
        cash = snapshot.account.cash
        resting = snapshot.open_orders
        if not snapshot.market_open or any(self.owns(o.symbol) for o in resting):
            return self._decision(symbol, "HOLD", 0, "market closed or a T-bill order is resting")
        held = max(0, math.floor(sum(p.quantity for p in snapshot.positions if p.symbol.upper() == symbol)))
        wanted = sum(value for day, value in self._wanted.values() if day == self._day(snapshot))
        spare = cash - self.reserve - wanted
        state = f"cash ${cash:,.0f}, reserve ${self.reserve:,.0f}, wanted by other orders ${wanted:,.0f}"
        if spare < 0 and (wanted > 0 or cash < self.reserve / 2):
            shares = min(held, math.ceil(-spare / price))
            if shares > 0:
                return self._decision(symbol, "SELL", shares, state)
        if spare > 0 and not resting:
            exposure = sum(abs(p.market_value) for p in snapshot.positions)
            room = min(spare, self.cap - held * price, self.max_total_exposure - exposure)
            shares = math.floor(room / price)
            if shares * price >= self.band:
                return self._decision(symbol, "BUY", shares, state)
        return self._decision(symbol, "HOLD", 0, state)

    def _decision(self, symbol: str, action: Literal["BUY", "SELL", "HOLD"], quantity: int, why: str) -> TradeDecision:
        return TradeDecision(
            symbol=symbol, action=action, quantity=quantity, confidence=CONFIDENCE if quantity else 0.0,
            rationale=f"idle cash in T-bills: {why}", strategy_id=BILLS_STRATEGY_ID,
            strategy_provenance=self.provenance, decision_source="policy_engine",
        )
