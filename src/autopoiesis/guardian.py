from __future__ import annotations

import math
from collections.abc import Callable
from datetime import datetime, timezone

from autopoiesis.models import BROKER_SIDE, DataSnapshot, GuardianResult, StrategySpec, TradeDecision

#: How a refusal for want of cash begins.
CASH_SHORT = "the order needs more cash than the account holds"
#: How a refusal by the limit on all holdings together begins.
TOTAL_FULL = "agent exposure"
BUY_RESTING = "another buy is still resting, and its cost is not in the account yet"


class Guardian:
    def __init__(
        self,
        *,
        allowlist: set[str] | frozenset[str],
        max_position_value: float,
        max_daily_loss: float,
        max_trades_per_day: int = 10,
        max_total_exposure: float | None = None,
        # A separate, absolute backstop on the whole account, including positions
        # outside the allowlist. Off by default: the agent cannot increase those,
        # so bounding the allowlist already bounds it. It exists for the case
        # where the account owner wants the total itself fenced, and it must be
        # set deliberately - turning it on is a real risk decision.
        max_account_value: float | None = None,
        min_confidence: float = 0.5,
        max_snapshot_age_seconds: int = 900,
        shorts: str = "off",
        universe: str = "allowlist",
        tradable: Callable[[], frozenset[str] | None] | frozenset[str] | None = None,
        min_price: float = 5.0,
        hold_only: set[str] | frozenset[str] | None = None,
        sleeve_strategy_id: str | None = None,
        bills: set[str] | frozenset[str] = frozenset(),
        max_non_bill_exposure: float | None = None,
    ):
        #: See config.AgentConfig.universe. `tradable` is the broker's set of active US equities on
        #: major exchanges (or a function returning it, refreshed daily by the gateway); when the
        #: universe needs it and it is unknown, the Guardian refuses rather than guess.
        self.universe = universe
        self._tradable = tradable
        self.min_price = min_price
        # A limit that is not a finite number is not a limit. Every comparison the Guardian makes
        # against it is False, so a NaN position cap approves orders it exists to refuse - and
        # nothing downstream reports it, because the refusals simply stop happening. `config`
        # rejects the value where it is read; this is the same invariant where the Guardian is
        # constructed, so a caller that does not go through the loader is covered too.
        for _field, _value in (
            ("max_position_value", max_position_value),
            ("max_daily_loss", max_daily_loss),
            ("max_total_exposure", max_total_exposure),
            ("max_account_value", max_account_value),
            ("max_non_bill_exposure", max_non_bill_exposure),
            ("min_confidence", min_confidence),
            ("min_price", min_price),
        ):
            if _value is None:
                continue
            if not math.isfinite(float(_value)):
                raise ValueError(f"{_field} must be a finite number; got {_value!r}")
        self.allowlist = frozenset(symbol.upper() for symbol in allowlist)
        self.max_position_value = max_position_value
        self.max_daily_loss = max_daily_loss
        self.max_trades_per_day = max_trades_per_day
        self.max_total_exposure = max_total_exposure
        self.max_account_value = max_account_value
        self.min_confidence = min_confidence
        self.max_snapshot_age_seconds = max_snapshot_age_seconds
        #: `off` refuses SHORT and COVER; `shadow` and `paper` let them be reviewed (shadow is
        #: enforced at the executor). See config.AgentConfig.shorts.
        self.shorts = shorts
        #: Assets the account holder has instructed the agent not to trade. A hold-only
        #: symbol may be held but never bought or sold by the agent. Enforced here, at
        #: the last gate before execution, so no strategy or model can bypass it.
        self.hold_only = frozenset(s.upper() for s in (hold_only or ()))
        #: Orders from this strategy keep the daily-loss refusal in full; see `_reduces_agent_holding`.
        #: Passed in rather than imported from `sleeve`, which would make the Guardian depend on it.
        self.sleeve_strategy_id = sleeve_strategy_id
        #: T-bill ETFs that hold idle cash (`bills.BillSleeve`), and the cap on everything else. The
        #: total limit was raised to make room for them (account holder, 2026-12-26); this second
        #: limit keeps that room from becoming more stock.
        self.bills = frozenset(s.upper() for s in bills)
        self.max_non_bill_exposure = max_non_bill_exposure
        if self.bills and max_non_bill_exposure is None:
            raise ValueError("T-bill ETFs need a cap on every other holding (max_non_bill_exposure)")

    def review(
        self,
        decision: TradeDecision,
        snapshot: DataSnapshot,
        mode: str = "paper",
        trades_today: int = 0,
        now: datetime | None = None,
        agent_position_quantity: float | None = None,
        agent_short_quantity: float | None = None,
    ) -> GuardianResult:
        if mode.strip().lower() != "paper":
            return GuardianResult(approved=False, reason="only paper mode is allowed")

        if decision.symbol != snapshot.symbol:
            return GuardianResult(approved=False, reason="decision symbol does not match data snapshot")

        if decision.symbol.upper() in self.hold_only and decision.action in {"BUY", "SELL", "SHORT", "COVER"}:
            return GuardianResult(
                approved=False,
                reason=f"hold-only asset: {decision.symbol} is on the account holder's hold list, "
                       f"so the agent may hold it but not trade it",
            )

        outside = self._outside_mandate(decision, snapshot)
        if outside is not None:
            return GuardianResult(approved=False, reason=outside)

        if self._is_stale(snapshot, now=now):
            return GuardianResult(approved=False, reason=self._stale_reason(snapshot, now=now))

        if decision.action == "HOLD":
            return GuardianResult(approved=True, reason="approved")

        # Every remaining check gates an actual order. The daily-loss limit used
        # to sit above the HOLD branch, so a deliberate no-op was journalled as
        # a risk REJECTION rather than a hold - misleading in the audit trail,
        # even though the reason is in SYSTEM_REJECTION_REASONS and so was never
        # charged against the strategy.
        if snapshot.account.daily_loss >= self.max_daily_loss and not self._reduces_agent_holding(
            decision, agent_position_quantity, agent_short_quantity
        ):
            return GuardianResult(approved=False, reason="daily loss limit reached")

        if not snapshot.account.day_start_equity_known:
            return GuardianResult(approved=False, reason="account day-start equity unavailable")

        if not snapshot.market_open:
            return GuardianResult(approved=False, reason="market is closed")

        if trades_today >= self.max_trades_per_day:
            return GuardianResult(approved=False, reason="max trades per day reached")

        if decision.confidence < self.min_confidence:
            return GuardianResult(approved=False, reason="decision confidence below minimum")

        order_value = decision.quantity * snapshot.last_price
        if decision.action in {"SHORT", "COVER"}:
            refusal = self._short_refusal(decision, snapshot, order_value, agent_short_quantity)
            if refusal is not None:
                return GuardianResult(approved=False, reason=refusal)
        if decision.action == "BUY":
            # The limit is named `max_position_value` and was read as bounding the
            # *position*. It did not: this test compared the order's own notional
            # against it, so every order under the cap passed and the position could
            # grow without limit. It reached 3.7x - 24 SPY shares worth $18,474
            # against a $5,000 cap - by repeating $769 buys, and the variable was
            # called `position_value`, so the name hid what the code measured.
            #
            # Bounding the order instead of the position is not a stricter rule, it
            # is a different one, and it was the single cause of the agent being
            # unable to explore: it filled its mandate on one symbol, then the model
            # - correctly, reading the documented intent - refused to add to a
            # position it believed was already over the limit.
            #
            # The quantity bounded is the agent's own holding, for the same reason
            # the SELL rule below uses it: shares the account owner put there are not
            # the agent's to risk. When that holding is unknown the account's own
            # figure for the symbol is used instead - an over-estimate, so the limit
            # can only be enforced more strictly, and available even when the journal
            # is not. Refusing outright would turn an unreadable journal into a
            # system that cannot trade at all, which is the brick, not the control.
            held = agent_position_quantity
            if held is None:
                held = sum(
                    p.quantity for p in snapshot.positions if p.symbol == decision.symbol
                )
            resulting_value = (held + decision.quantity) * snapshot.last_price
            if resulting_value > self.max_position_value:
                return GuardianResult(
                    approved=False,
                    reason=(
                        f"this buy would leave {resulting_value:.2f} {decision.symbol} "
                        f"held against a max_position_value of "
                        f"{self.max_position_value:.2f}"
                    ),
                )

        if decision.action == "BUY" and snapshot.account.buying_power < order_value:
            return GuardianResult(approved=False, reason="insufficient buying power")

        if decision.action == "SELL" and not self._has_position(snapshot, decision.symbol, decision.quantity):
            return GuardianResult(approved=False, reason="cannot sell more than known holdings")

        # A SELL must also be bounded by what *the agent* holds, not only by what the
        # account holds. The account check above is necessary and not sufficient: the
        # agent bought 23 shares, the account held 52, and a single SELL of 52 was
        # approved and filled - liquidating 29 shares of a pre-existing position the
        # agent never bought, which is 56% of the owner's holding.
        #
        # This is an asymmetry in the earlier exposure-scoping work: bounding the
        # allowlist book was justified because "the agent cannot increase" exposure
        # outside it. It plainly can *decrease* it, without limit, by selling the
        # owner's shares.
        #
        # When the agent's own holding is unknown the answer is to refuse, not to
        # allow. Refusing a SELL is recoverable - the next cycle retries, and the
        # position is unchanged - whereas liquidating someone's position is not. The
        # cost of this rule being wrong is a missed exit, which is why the reason
        # states it plainly.
        if decision.action == "SELL":
            if agent_position_quantity is None:
                return GuardianResult(
                    approved=False,
                    reason=(
                        "the agent's own holding of "
                        f"{decision.symbol} is unknown, so a SELL cannot be "
                        "bounded; refusing rather than risk selling the account "
                        "owner's shares"
                    ),
                )
            if decision.quantity > agent_position_quantity:
                return GuardianResult(
                    approved=False,
                    reason=(
                        f"cannot sell {decision.quantity} {decision.symbol}; the "
                        f"agent holds {agent_position_quantity:g}. The account may "
                        "hold more, but those shares are not the agent's to sell"
                    ),
                )

        if self._has_conflicting_open_order(snapshot, decision):
            return GuardianResult(approved=False, reason="conflicting open order exists")

        # The exposure cap bounds the agent's own book, not the account's.
        #
        # It used to sum every position, which counted a $37k bond allocation the
        # agent has no mandate over and cannot change: BIL and TLT are not in the
        # allowlist, so it can neither buy them nor is it permitted to sell them.
        # Against a $20k cap that left the agent zero usable exposure, and a limit
        # that forbids every trade is not risk management - it is a brick. The
        # agent can only *increase* exposure by buying allowlist symbols, so
        # bounding allowlist exposure bounds everything the agent is able to do.
        #
        # The cap value is unchanged, and both numbers are reported so the
        # accounting stays auditable rather than merely convenient.
        # Absolute values: a short position's market value is negative, and netting it against
        # longs would let a short *raise* the room left for buying. Exposure is gross.
        # Under a universe wider than the allowlist the agent may trade every position, so its
        # book is the whole account; otherwise only the allowlist's.
        mandate_value = sum(
            abs(pos.market_value)
            for pos in snapshot.positions
            if self.universe != "allowlist" or pos.symbol in self.allowlist
        )
        account_value = sum(abs(pos.market_value) for pos in snapshot.positions)
        if (
            self.max_non_bill_exposure is not None and decision.action in {"BUY", "SHORT"}
            and decision.symbol.upper() not in self.bills
        ):
            other = sum(abs(p.market_value) for p in snapshot.positions if p.symbol.upper() not in self.bills)
            if other + order_value > self.max_non_bill_exposure:
                return GuardianResult(
                    approved=False,
                    reason=(
                        f"holdings other than T-bill ETFs {other:.2f} + {order_value:.2f} "
                        f"exceed the {self.max_non_bill_exposure:.2f} limit"
                    ),
                )
        # After the cap on everything but bills, so that for any other symbol this reason means the
        # bills are in the way (`BillSleeve.note` sells them for it).
        if self.max_total_exposure is not None and decision.action in {"BUY", "SHORT"}:
            if mandate_value + order_value > self.max_total_exposure:
                return GuardianResult(
                    approved=False,
                    reason=(
                        f"{TOTAL_FULL} {mandate_value:.2f} + {order_value:.2f} "
                        f"exceeds the {self.max_total_exposure:.2f} limit "
                        f"(allowlist symbols only; account total is {account_value:.2f})"
                    ),
                )
        if self.max_account_value is not None and decision.action in {"BUY", "SHORT"}:
            if account_value + order_value > self.max_account_value:
                return GuardianResult(
                    approved=False,
                    reason=(
                        f"account total {account_value:.2f} + {order_value:.2f} "
                        f"exceeds the {self.max_account_value:.2f} account limit"
                    ),
                )
        if decision.action == "BUY" and any(
            o.side == "BUY" and o.symbol != decision.symbol for o in snapshot.open_orders
        ):
            # A resting buy is not in the positions or the cash yet, so every check above would hand
            # out the room it is about to use. One buy at a time.
            return GuardianResult(approved=False, reason=BUY_RESTING)
        if decision.action == "BUY" and self.bills and order_value > snapshot.account.cash:
            # Buying power includes a margin loan. With idle cash in T-bills the account is close to
            # fully invested, so a buy waits until bills are sold for it instead of borrowing. Last,
            # so that this reason means cash is all that was missing (`BillSleeve.note` sells on it).
            return GuardianResult(
                approved=False,
                reason=f"{CASH_SHORT}: {order_value:.2f} needed, {snapshot.account.cash:.2f} held",
            )

        return GuardianResult(approved=True, reason="approved")

    def _reduces_agent_holding(
        self,
        decision: TradeDecision,
        agent_position_quantity: float | None,
        agent_short_quantity: float | None,
    ) -> bool:
        """At the daily-loss limit, may this order go on to the remaining checks?

        The limit used to refuse every non-HOLD, so on the one day a position was losing the agent
        could not sell it. `daily_loss` is whole-account equity against the day's start, so a held
        position's mark-to-market already counts toward the limit; the limit stopped new orders
        and nothing else. Reducing what the agent itself holds is the one order that cannot add
        exposure, so it is let through to every other gate unchanged: market open, staleness,
        confidence, trades per day, hold-only, and the checks that the quantity is within the
        agent's own holding. BUY and SHORT stay refused.

        The core sleeve is a deliberate risk product and keeps today's refusal, so the limit does
        not start trading it. This makes nothing sell by itself; it only stops blocking the exit.
        """
        if self.sleeve_strategy_id is not None and decision.strategy_id == self.sleeve_strategy_id:
            return False
        if decision.action == "SELL":
            held = agent_position_quantity
        elif decision.action == "COVER":
            held = agent_short_quantity
        else:
            return False
        return held is not None and 0 < decision.quantity <= held

    def review_strategy(self, strategy: StrategySpec) -> GuardianResult:
        if not set(strategy.symbols).issubset(self.allowlist):
            return GuardianResult(approved=False, reason="strategy contains symbols outside the allowlist")
        if strategy.max_position_value > self.max_position_value:
            return GuardianResult(approved=False, reason="strategy position value exceeds hard limit")
        # A FIXED_SIZE strategy submits its confidence verbatim, and the decision
        # path rejects anything under min_confidence. Admission accepted confidence
        # anywhere in [0, 1], so a strategy could be admitted that was incapable of
        # ever placing an order. One SELL was rejected 100% of the time on exactly
        # this and nothing in the system said why. Reject it at the door instead.
        confidence = strategy.parameters.get("confidence")
        if isinstance(confidence, (int, float)) and float(confidence) < self.min_confidence:
            return GuardianResult(
                approved=False,
                reason=(
                    f"strategy confidence {float(confidence):.2f} is below the "
                    f"guardian minimum {self.min_confidence:.2f}, so it could never execute"
                ),
            )
        return GuardianResult(approved=True, reason="approved")

    def _is_stale(self, snapshot: DataSnapshot, *, now: datetime | None) -> bool:
        """Is *either* the clock or the market for this symbol too old to trade on?

        `snapshot.timestamp` is the broker's clock. `snapshot.quote_time` is when the quote - the bid
        and ask - was last observed, and it is the one that says whether this symbol's market is
        alive. A snapshot with a fresh clock over a market that stopped quoting used to pass this
        check, so the quote's own time is kept and compared.

        It carried the *trade*'s timestamp until 2026-10-18, which made the gate refuse the wrong
        thing: a symbol whose last print lagged its quote was refused for a "stale quote" while its
        bid and ask were current. Measured that day across 2,495 journalled cycles: 82 refusals
        naming a stale price quote, 47 of them inside one hour on 2026-10-15 with the reported age
        climbing from 1,172s to 4,834s for SPY - a frozen print timestamp, not a dead market.

        The price's own age has not been dropped, only moved: `snapshot.price_time` carries it, and
        the decision context reports it to the model as `last_trade_age_seconds`. What changed is
        that it is *known* rather than gating, because the account holder's decision of 2026-10-18
        was to keep pricing decisions on the last trade and to measure freshness against the quote.

        The two are checked separately and the reason names which one failed, because "data snapshot
        is stale" against a clock that reads now is unactionable for an operator.
        """
        current = now or datetime.now(timezone.utc)
        for label, value in (("snapshot", snapshot.timestamp), ("price quote", snapshot.quote_time)):
            if value is None:
                continue  # nothing reported to check, which is not the same as stale
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            age = (current - value).total_seconds()
            if age > self.max_snapshot_age_seconds:
                return True
            if age < -self.max_snapshot_age_seconds:
                # A quote the broker dates ahead of now is not a reason to be more confident in it.
                return True
        return False

    def _stale_reason(self, snapshot: DataSnapshot, *, now: datetime | None) -> str:
        """Which of the two is stale, so a refusal an operator can act on."""
        current = now or datetime.now(timezone.utc)
        aged = []
        for label, value in (("snapshot", snapshot.timestamp), ("price quote", snapshot.quote_time)):
            if value is None:
                continue
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            age = (current - value).total_seconds()
            if abs(age) > self.max_snapshot_age_seconds:
                aged.append((abs(age), label, age))
        if not aged:
            return "data snapshot is stale"
        # The worst offender is named, so a refusal points at the thing an operator can act on.
        # Ordering by the label instead would report "snapshot" whenever the clock was also stale,
        # which is the wrong answer when the price is the one that has moved.
        _, label, age = max(aged)
        direction = "stale" if age > 0 else "in the future"
        return (f"the {label} is {abs(age):.0f}s {direction}, beyond the "
                f"{self.max_snapshot_age_seconds}s limit")

    def _outside_mandate(self, decision: TradeDecision, snapshot: DataSnapshot) -> str | None:
        """Why this symbol may not be traded, or None. The one place the universe is decided."""
        symbol = decision.symbol
        if symbol in self.allowlist:
            return None
        held = any(pos.symbol == symbol and pos.quantity != 0 for pos in snapshot.positions)
        if held and (decision.action == "SELL" or self.universe != "allowlist"):
            return None  # an exit of what the account holds was always allowed; a wider universe allows more
        if self.universe == "tradable":
            if len(symbol) == 5 and symbol[-1] in "WUR":
                return "symbol is a warrant, unit or right, not a stock"
            known = self._tradable() if callable(self._tradable) else self._tradable
            if known is None:
                return "the tradable universe is unknown, so a symbol outside the allowlist is refused"
            if symbol not in known:
                return "symbol is not a tradable US equity on a major exchange"
            if snapshot.last_price < self.min_price:
                return "symbol is priced below the minimum"
            return None
        return "symbol is outside the allowlist"

    def _has_position(self, snapshot: DataSnapshot, symbol: str, quantity: int) -> bool:
        positions = [pos for pos in snapshot.positions if pos.symbol == symbol]
        if not positions:
            return False
        return sum(pos.quantity for pos in positions) >= quantity

    def _short_refusal(
        self,
        decision: TradeDecision,
        snapshot: DataSnapshot,
        order_value: float,
        agent_short_quantity: float | None,
    ) -> str | None:
        """The short-selling rule: its own limits, and nothing here relaxes another check.

        A SHORT is refused while the account holds any long in the symbol. Alpaca nets long
        and short in one account, so the sell would first liquidate that long - the owner's
        shares, in the case that matters: the 29-share incident by another route.
        """
        if self.shorts not in {"shadow", "paper"}:
            return "short selling is off (AUTOPOIESIS_SHORTS)"
        held = sum(p.quantity for p in snapshot.positions if p.symbol == decision.symbol)
        if decision.action == "SHORT":
            if held > 0:
                return (
                    f"the account holds {held:g} {decision.symbol} long; a short would sell "
                    "those shares first, so it is refused until the account is flat"
                )
            # Unknown agent short: the account's own short is an over-estimate, so the cap can
            # only bind harder.
            short_now = agent_short_quantity if agent_short_quantity is not None else max(0.0, -held)
            resulting = (short_now + decision.quantity) * snapshot.last_price
            if resulting > self.max_position_value:
                return (
                    f"this short would leave {resulting:.2f} {decision.symbol} short against a "
                    f"max_position_value of {self.max_position_value:.2f}"
                )
            if snapshot.account.buying_power < order_value:
                return "insufficient buying power to carry the short"
            return None
        # COVER: only what the agent itself shorted, and only if it is known.
        if agent_short_quantity is None:
            return (
                f"the agent's own short in {decision.symbol} is unknown, so a COVER cannot be "
                "bounded; refusing"
            )
        if decision.quantity > agent_short_quantity:
            return (
                f"cannot cover {decision.quantity} {decision.symbol}; the agent is short "
                f"{agent_short_quantity:g}"
            )
        return None

    def _has_conflicting_open_order(self, snapshot: DataSnapshot, decision: TradeDecision) -> bool:
        side = BROKER_SIDE.get(decision.action, decision.action).upper()
        return any(
            order.symbol == decision.symbol and order.side.upper() in {side, decision.action}
            for order in snapshot.open_orders
        )
