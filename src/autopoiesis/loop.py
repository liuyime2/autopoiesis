from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from autopoiesis.fill_reconciler import FILL_EVENT, confirmed_fill_events

#: How much of the end of the journal to scan for new fills. Fills are rare (a few per day)
#: and always at the end, so 256 KB is hundreds of cycles of headroom. A full read of the
#: 26 MB journal to answer "did a fill happen since the last cycle" was 21s of the 24s
#: remainder `CycleRecord.timings` reported on 2026-10-26.
_FILL_TAIL_BYTES = 256 * 1024


def _count_fill_events_in_tail(journal) -> int:
    """How many ORDER_FILL_CONFIRMED events sit in the tail of the journal.

    Fills are rare and always appended at the end, so a tail scan is enough to detect a new
    one. Returns -1 when the journal cannot be read, so the caller recomputes rather than
    reusing a stale cache.
    """
    path = getattr(journal, "path", None)
    if path is None:
        return -1
    try:
        size = path.stat().st_size
    except OSError:
        return -1
    budget = min(size, _FILL_TAIL_BYTES)
    start = size - budget
    try:
        with path.open("rb") as handle:
            handle.seek(start)
            blob = handle.read(budget)
    except OSError:
        return -1
    text = blob.decode("utf-8", errors="replace")
    if start > 0:
        # The first piece may be a torn line; drop it.
        nl = text.find("\\n")
        if nl >= 0:
            text = text[nl + 1:]
    return text.count('"event_type":"ORDER_FILL_CONFIRMED"')
from autopoiesis.basket import BasketSleeve
from autopoiesis.bills import BillSleeve
from autopoiesis.models import CycleRecord, DecisionIntervention, JournalEvent, TradeDecision
from autopoiesis.sleeve import SLEEVE_STRATEGY_ID, CoreSleeve

#: What the loop writes when the decision engine's output could not be used. A module constant
#: rather than a literal at the one call site, because the daemon reads it to decide whether the
#: model was consulted and failed - and a reason string that exists in two places is a reason the
#: two can drift until the monitor quietly stops distinguishing an outage from a decline.
FAIL_CLOSED_RATIONALE = "fail-closed HOLD after invalid decision engine output"


class TradingLoop:
    # An order submitted this recently, with no fill confirmation, is treated as still in
    # flight. Long enough to cover a lost broker response and a restart; short enough that a
    # genuinely stuck order is reconciled rather than silently blocking trading.
    IN_FLIGHT_WINDOW_MINUTES = 30

    def __init__(
        self,
        *,
        data_gateway,
        decision_engine,
        guardian,
        executor,
        journal,
        mode: str,
        trade_counter=None,
        now: Callable[[], datetime] | None = None,
        manage_account: bool = False,
    ):
        self.data_gateway = data_gateway
        self.decision_engine = decision_engine
        self.guardian = guardian
        self.executor = executor
        #: Failures reading the agent's own holdings. A SELL is refused while this
        #: is non-empty, so a broken journal cannot silently widen what may be sold.
        self._agent_holding_errors: list[str] = []
        self.journal = journal
        self.mode = mode
        self.trade_counter = trade_counter
        #: What time the Guardian should judge snapshot freshness against.
        #:
        #: `None` keeps live behaviour exactly: the Guardian falls back to
        #: `datetime.now`. It exists because the staleness check compares the snapshot's
        #: timestamp against the current time, so a replay over real bars from last week
        #: was refused on all 847 cycles as "data snapshot is stale" - correctly, since
        #: those bars really are stale. Pointing this at the replayed session's own clock
        #: runs the *same* check against the correct time base rather than weakening it,
        #: which is the difference between testing the real risk path and testing a
        #: system that nobody ships.
        self.now = now
        #: With the account holder's consent (`AUTOPOIESIS_MANAGE_ACCOUNT=true`) a SELL is
        #: bounded by the account's position rather than by the agent's own fills.
        self.manage_account = manage_account
        #: The core sleeve, when the account holder has enabled it (`sleeve.CoreSleeve`). It is asked
        #: first; None from it means the ordinary decision engine decides.
        self.sleeve: CoreSleeve | None = None
        #: The v6 forward basket, when the account holder has enabled it (`basket.BasketSleeve`). It
        #: is asked after the core sleeve, about the symbols it owns, which no other path trades.
        self.basket: BasketSleeve | None = None
        #: Idle cash in T-bill ETFs, when the account holder has enabled it (`bills.BillSleeve`).
        self.bills: BillSleeve | None = None

    def _identical_order_already_in_flight(self, decision: TradeDecision) -> str | None:
        """A client_order_id of the client_order_id of a submission we never saw fill.

        `AlpacaPaperExecutor.client_order_id` hashes the cycle id, and every cycle gets a
        fresh uuid4 - so a retry produces a different id and the broker cannot deduplicate it.
        The only backstop was Guardian's check against *resting broker* orders, which catches
        an order the broker still holds open and misses the common case: the order filled
        immediately and the response was lost.

        So this reads the journal for a submission with the same symbol, action, quantity and
        strategy that no ORDER_FILL_CONFIRMED event has since matched. That is exactly the
        state where re-submitting doubles the position. Returning the reason lets the caller
        record a skipped cycle rather than silently doing less than it appears to.

        Scoped to a window: an order submitted hours ago with no fill confirmation is a
        different problem - reconciliation, not duplication - and must not block trading
        forever.

        Both reads are asked for the window rather than for the whole history, because that is
        the question. Measured 2026-10-22: neither clause below can use anything older than
        `IN_FLIGHT_WINDOW_MINUTES` (a submission outside it is skipped on age, and a fill only
        matters for a submission inside it), and reading the whole journal anyway cost 15.78 s of
        a 75.1 s cycle on the live journal - every cycle, because the daemon's own append changed
        the file signature and the parse cache therefore never hit.
        """
        if self.journal is None or decision.action == "HOLD":
            return None
        window = timedelta(minutes=self.IN_FLIGHT_WINDOW_MINUTES)
        now = datetime.now(timezone.utc)
        since = now - window
        confirmed: set[str] = set()
        submitted: list[tuple[datetime, str, str]] = []
        try:
            for event in self.journal.read_events(since=since):
                if event.event_type == FILL_EVENT:
                    coid = event.payload.get("client_order_id")
                    if isinstance(coid, str):
                        confirmed.add(coid)
            for record in self.journal.read_all(since=since):
                execution = record.execution
                if execution.status != "SUBMITTED":
                    continue
                other = record.decision
                if (
                    other.action == decision.action
                    and other.symbol == decision.symbol
                    and float(other.quantity) == float(decision.quantity)
                    and (other.strategy_id or "") == (decision.strategy_id or "")
                ):
                    submitted.append((
                        record.snapshot.timestamp,
                        execution.client_order_id or "",
                        record.cycle_id,
                    ))
        except Exception as exc:
            # Unavailable journal means the guard cannot vouch either way. Skipping is the
            # safe direction: a missed order is recoverable, a doubled position is not.
            return f"journal unavailable, refusing to re-submit without an in-flight check: {exc}"

        for when, coid, cycle in submitted:
            if coid and coid in confirmed:
                continue
            if now - when > window:
                continue
            return (
                f"an identical order was submitted in cycle {cycle} at {when.isoformat()} "
                f"({coid or 'no client_order_id'}) and no fill confirmation has been "
                f"recorded since; re-submitting would double the position"
            )
        return None

    def _sellable_holding(self, symbol: str, snapshot) -> float | None:
        """What a SELL of `symbol` may reach: the account's position when the agent manages
        the whole account, otherwise only what the agent itself bought."""
        if self.manage_account:
            return float(sum(p.quantity for p in snapshot.positions if p.symbol == symbol and p.quantity > 0))
        return self._agent_holding(symbol)

    def _agent_holding(self, symbol: str) -> float | None:
        """Shares of `symbol` the agent itself bought and has not sold.

        Computed from ORDER_FILL_CONFIRMED events, so it reflects only what this
        agent did. `None` when the journal is unavailable, which makes the Guardian
        refuse a SELL rather than fall back to the account's figure - the safe
        direction, since a missed exit is recoverable and selling the owner's shares
        is not.

        The events are replayed in timestamp order and clamped at zero on the way.
        Summing the SELLs as one total was wrong in a way that only surfaced once the
        agent actually held shares: this journal contains a SELL of 52 SPY preceded by
        23 agent BUY fills - 29 of those shares belonging to the account owner - and
        followed by 10 further agent BUYs. A commutative sum gives 33 - 52 = -19 and
        reports the agent as holding nothing, so the Guardian refused every exit and
        the agent could never close a position it demonstrably owned, against a
        broker holding of 10. Replaying in order gives 23 - 52 + 10 = 10, floored to
        0, which is the real figure and matches the broker exactly.

        Flooring is what makes the oversell visible instead of netted away. The 29
        owner shares were liquidated by an order this agent submitted, but no
        arithmetic should hand the agent a credit for them; the clamp keeps the
        holding at what the agent can legitimately sell and leaves the historical
        29-share discrepancy documented rather than absorbed into a balance.
        """
        if self.journal is None:
            return None
        cache = getattr(self, "_agent_holding_cache", None)
        if cache is None:
            cache = {}
            self._agent_holding_cache = cache
        if not getattr(self, "_holding_cache_prewarmed", False):
            self._prewarm_holding_cache()
        tail_count = _count_fill_events_in_tail(self.journal)
        cached = cache.get(symbol)
        if cached is not None and cached[0] == tail_count and tail_count >= 0:
            return cached[1]
        try:
            events = [
                event
                for event in confirmed_fill_events(self.journal.read_events())
                if (event.payload or {}).get("symbol") == symbol
                and isinstance((event.payload or {}).get("filled_quantity"), (int, float))
            ]
            # read_events does not promise chronological order, and the replay above
            # depends on it: an out-of-order SELL would deduct against shares that
            # had not been bought yet.
            events.sort(key=lambda event: event.timestamp)
            quantity = 0.0
            for event in events:
                payload = event.payload or {}
                raw_filled = payload.get("filled_quantity")
                if not isinstance(raw_filled, (int, float)):
                    continue
                filled = float(raw_filled)
                side = str(payload.get("side", "")).upper()
                if side == "BUY":
                    quantity += filled
                elif side == "SELL":
                    quantity -= filled
                quantity = max(0.0, quantity)
        except Exception as exc:
            # An unreadable journal means the holding is genuinely unknown, and
            # unknown is exactly the case the Guardian refuses. Recorded rather than
            # swallowed, because a silent `None` here looks identical to a
            # legitimate "the agent holds nothing".
            self._agent_holding_errors.append(f"{type(exc).__name__}: {exc}")
            return None
        result = quantity if quantity > 1e-9 else 0.0
        cache[symbol] = (tail_count, result)
        return result

    def _agent_short(self, symbol: str) -> float | None:
        """Shares of `symbol` the agent itself has shorted and not covered.

        Replayed from ORDER_FILL_CONFIRMED events whose side is the decision's own SHORT or
        COVER - kept apart from the long book, so a cover can never be read as a buy of the
        owner's position or a sell as a short. Clamped at zero in order, like the long side.
        None when the journal cannot be read: the Guardian then refuses a COVER.
        """
        read = getattr(self.journal, "read_events", None)
        if read is None:
            return None
        cache = getattr(self, "_agent_short_cache", None)
        if cache is None:
            cache = {}
            self._agent_short_cache = cache
        # Pre-warm on the first call: one full read populates the cache for every symbol
        # that has fills, so the first round does not pay 17.8s per symbol. Measured
        # 2026-10-28: 15 cycles had remainder > 10s, all first encounters of new symbols.
        if not getattr(self, "_holding_cache_prewarmed", False):
            self._prewarm_holding_cache()
        tail_count = _count_fill_events_in_tail(self.journal)
        cached = cache.get(symbol)
        if cached is not None and cached[0] == tail_count and tail_count >= 0:
            return cached[1]
        try:
            events = sorted(
                (
                    e for e in confirmed_fill_events(read())
                    if (e.payload or {}).get("symbol") == symbol
                    and isinstance((e.payload or {}).get("filled_quantity"), (int, float))
                ),
                key=lambda e: e.timestamp,
            )
            short = 0.0
            for event in events:
                payload = event.payload or {}
                side = str(payload.get("side", "")).upper()
                raw_filled = payload.get("filled_quantity")
                if not isinstance(raw_filled, (int, float)):
                    continue
                filled = float(raw_filled)
                if side == "SHORT":
                    short += filled
                elif side == "COVER":
                    short = max(0.0, short - filled)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            self._agent_holding_errors.append(f"{type(exc).__name__}: {exc}")
            return None
        result = short if short > 1e-9 else 0.0
        cache[symbol] = (tail_count, result)
        return result

    def _prewarm_holding_cache(self) -> None:
        """One full read populates the cache for every symbol that has fills.

        Measured 2026-10-28: 15 cycles had remainder > 10s, all first encounters of new
        symbols, each paying 17.8s for a full read. Pre-warming pays that cost once at
        session start so the first round is as fast as the rest.
        """
        self._holding_cache_prewarmed = True
        if self.journal is None:
            return
        try:
            all_events = self.journal.read_events()
        except Exception:
            return
        fills = confirmed_fill_events(all_events)
        symbols = {str((e.payload or {}).get("symbol", "")).upper() for e in fills if (e.payload or {}).get("symbol")}
        for symbol in symbols:
            try:
                self._agent_holding(symbol)
            except Exception:
                pass
            try:
                self._agent_short(symbol)
            except Exception:
                pass

    def run_once(self, symbol: str) -> CycleRecord | None:
        cycle_id = str(uuid4())
        started = time.monotonic()
        timings: dict[str, float] = {}
        try:
            snapshot = self.data_gateway.snapshot(symbol)
        except Exception as exc:
            # A cycle with no broker snapshot cannot produce a CycleRecord, and
            # inventing one would be fabricated data (AGENTS.md 2). Journal the
            # failure as an event instead so the evaluator, reflector and
            # curriculum can see that it happened at all.
            self._journal_cycle_failure(cycle_id, symbol, exc)
            return None
        timings["snapshot_ms"] = round((time.monotonic() - started) * 1000.0, 1)
        decision_started = time.monotonic()
        errors: list[str] = []
        try:
            sleeve_decision = self.sleeve.plan(snapshot) if self.sleeve is not None else None
            if sleeve_decision is not None:
                decision = sleeve_decision
            elif self.sleeve is not None and snapshot.symbol.upper() == self.sleeve.symbol:
                # The sleeve is the sole controller of its symbol. When it has nothing to say
                # (inside the band, or no usable forecast) the normal decision engine must not
                # trade the same position: that is the mutually-cancelling path the 2026-10-29
                # review found, where the sleeve bought and a TREND_FOLLOW sold the same SPY.
                decision = TradeDecision(
                    symbol=snapshot.symbol,
                    action="HOLD",
                    quantity=0,
                    confidence=0.0,
                    rationale="core sleeve holds this symbol exclusively; no rebalance needed this cycle",
                    strategy_id=SLEEVE_STRATEGY_ID,
                    strategy_provenance=getattr(self.sleeve, "provenance", None),
                    decision_source="policy_engine",
                )
            elif self.basket is not None and self.basket.owns(snapshot.symbol):
                # Exclusive like the sleeve's symbol: a basket name with nothing to trade is HOLD,
                # never handed to the decision engine, so two controllers cannot fight over it.
                decision = self.basket.plan(snapshot) or self.basket.hold(snapshot)
            elif self.bills is not None and self.bills.owns(snapshot.symbol):
                decision = self.bills.plan(snapshot)
            elif hasattr(self.decision_engine, "decide_snapshot"):
                decision = self.decision_engine.decide_snapshot(snapshot)
            else:
                decision = self.decision_engine.decide(self._decision_context(snapshot))
        except Exception as exc:
            errors.append(f"decision_error: {exc}")
            decision = TradeDecision(
                symbol=snapshot.symbol,
                action="HOLD",
                quantity=0,
                confidence=0.0,
                rationale=FAIL_CLOSED_RATIONALE,
            )
        timings["decision_ms"] = round((time.monotonic() - decision_started) * 1000.0, 1)
        trades_today = 0
        if self.trade_counter is not None:
            # `trades_today` reads the journal (~2.5s on the live file) and only changes
            # when a submission is recorded. Cache it per day and invalidate after any
            # SUBMITTED execution below, so the second...sixth symbol in a round does not
            # pay for it again and a new submission is reflected on the next cycle.
            today = (self.now() if self.now else datetime.now(timezone.utc)).astimezone(timezone.utc).date()
            cache = getattr(self, "_trades_today_cache", None)
            dirty = getattr(self, "_trades_today_dirty", True)
            if cache is not None and cache.get("day") == today and not dirty:
                trades_today = cache["value"]
            else:
                try:
                    trades_today = self.trade_counter.trades_today()
                except Exception as exc:
                    errors.append(f"trade_counter_error: {exc}")
                    decision = TradeDecision(
                        symbol=snapshot.symbol,
                        action="HOLD",
                        quantity=0,
                        confidence=0.0,
                        rationale="fail-closed HOLD after trade counter error",
                        strategy_id=decision.strategy_id,
                    )
                else:
                    self._trades_today_cache = {"day": today, "value": trades_today}
                    self._trades_today_dirty = False
        # Additions need a verdict; holds do not.
        #
        # The account holder's instruction, 2026-10-20: a strategy that has not passed the screen
        # must not accumulate. Measured before implementing it: three strategies had a verdict and
        # all three were INCONCLUSIVE_INSUFFICIENT_EVIDENCE, and the BIL accumulator had no verdict
        # at all - so this stops every addition the agent was making, which is what "not passed"
        # means taken literally.
        #
        # It does not freeze the loop. A blocked BUY becomes a HOLD that is still journalled with
        # the strategy's provenance, the screen scores HOLDs as well as trades (`GOOD_HOLD` is in
        # the informative set), and a strategy that passes is then free to add. What it removes is
        # only the ability to spend capital before earning the right to.
        intervention: DecisionIntervention | None = None
        if decision.action == "BUY":
            allowed = getattr(self, "accumulation_allowed", None)
            if allowed is not None and not allowed(decision.strategy_id):
                # Kept before the substitution, because after it the record can no longer say what
                # the model wanted. This is the difference between "the model chose to hold" and
                # "the system refused the model's buy", and only one of those is the model's.
                intervention = DecisionIntervention(
                    reason="the strategy has not passed the screen, so it may hold but not add",
                    original_action=decision.action,
                    original_quantity=decision.quantity,
                    original_confidence=decision.confidence,
                    original_rationale=decision.rationale,
                )
                # `model_copy`, not a fresh TradeDecision. A fresh one took the model's
                # `decision_source` away - it defaults to "baseline" - and took
                # `strategy_provenance` with it, so the converted decision read as
                # UNKNOWN_PROVENANCE. Measured 2026-10-20 over the first session with this rule:
                # all 33 converted holds were unscorable, which is the evidence that lets a
                # strategy earn the right to add, and `market-open-verify` failed the same session
                # with SESSION_PROVENANCE_INVALID. A rule that destroys the evidence it depends on
                # is worse than no rule.
                decision = decision.model_copy(update={
                    "action": "HOLD",
                    "quantity": 0,
                    "confidence": 0.0,
                    "rationale": (
                        "selection_unavailable: this strategy has not passed the screen, so it may "
                        "hold but not add; capitals need a verdict before they are spent"
                    ),
                })
        guardian_result = self.guardian.review(
            decision,
            snapshot,
            mode=self.mode,
            now=self.now() if self.now else None,
            trades_today=trades_today,
            # What the agent itself holds, so a SELL cannot reach the account
            # owner's pre-existing shares. Derived from the journal's own confirmed
            # fills rather than from the account snapshot, because the account
            # snapshot is exactly the number that let 29 shares of someone else's
            # position be sold.
            agent_position_quantity=self._sellable_holding(decision.symbol, snapshot),
            # And what it is short, from the same fills, for the same reason on the other side.
            agent_short_quantity=self._agent_short(decision.symbol),
        )
        if self.bills is not None:
            self.bills.note(decision, snapshot, guardian_result)
        # Refuse to re-submit an order this agent already submitted and has not seen fill.
        # A lost broker response looks exactly like a decision that was never acted on, and
        # the two produce opposite results: one wasted cycle, or one doubled position.
        in_flight = self._identical_order_already_in_flight(decision)
        if in_flight is not None:
            decision = decision.model_copy(update={
                "action": "HOLD",
                "quantity": 0,
                "rationale": f"skip: {in_flight}",
            })
            guardian_result = self.guardian.review(
                decision, snapshot, mode=self.mode,
                now=self.now() if self.now else None,
                trades_today=trades_today,
                agent_position_quantity=self._sellable_holding(decision.symbol, snapshot),
                agent_short_quantity=self._agent_short(decision.symbol),
            )
            # Deliberately NOT appended to `errors`.
            #
            # `record.error` feeds `StrategyResult.errors`, which is the numerator of the
            # lifecycle's failure rate: >= 0.75 retires a strategy as a "severe operational
            # failure" and > 0.25 pauses it for "error rate above lifecycle threshold".
            # Charging the guard for firing therefore retires the strategies that trade
            # most, because a strategy that wants to trade while its order is pending is
            # precisely a strategy that trades. Measured on this journal, every FIXED_SIZE
            # strategy carrying errors had `in_flight_order` as the only error text -
            # fixed-size-sell-005 (3), fixed-size-probe-0001 (3), fixed-size-sell-006 (4) -
            # and all three are PAUSED or RETIRED, while fixed-size-buy-001 (21 informative
            # decisions) and tiny-fixed-size-001, the two with no errors at all, are the only
            # ones that survived. The cycle this guard produces submits nothing, takes no
            # risk and ends in a fail-safe HOLD: it is the guard working, not a failure.
            #
            # Nothing is lost by dropping it. The skip stays on the cycle twice over: the
            # decision's own rationale carries the specific reason, and the executor
            # returns SKIPPED, which the evaluator counts as a skipped order.
            #
            # This is the same shape as `SYSTEM_REJECTION_REASONS` on the Guardian's
            # rejection channel, where a refusal the system issued correctly stopped
            # counting against the strategy. The error channel never got that split.

        execution_started = time.monotonic()
        execution = self.executor.execute(decision, guardian_result, cycle_id=cycle_id)
        timings["execution_ms"] = round((time.monotonic() - execution_started) * 1000.0, 1)
        timings["cycle_ms"] = round((time.monotonic() - started) * 1000.0, 1)
        # A submission changes today's trade count; the cache above must not hide it.
        if getattr(execution, "status", None) == "SUBMITTED":
            self._trades_today_dirty = True
        record = CycleRecord(
            cycle_id=cycle_id,
            snapshot=snapshot,
            decision=decision,
            guardian=guardian_result,
            execution=execution,
            strategy_id=decision.strategy_id,
            error="; ".join(errors) or None,
            intervention=intervention,
            timings=timings,
        )
        self.journal.append(record)
        return record

    def _journal_cycle_failure(self, cycle_id: str, symbol: str, exc: Exception) -> None:
        event = JournalEvent(
            event_id=str(uuid4()),
            event_type="CYCLE_FAILED",
            timestamp=datetime.now(tz=timezone.utc),
            status="FAILED",
            message=f"{type(exc).__name__}: {exc}",
            cycle_id=cycle_id,
            payload={
                "symbol": symbol.upper(),
                "error_type": type(exc).__name__,
                "error": str(exc),
                "paper_only": True,
            },
        )
        try:
            self.journal.append_event(event)
        except Exception:
            pass

    def _decision_context(self, snapshot) -> dict:
        return {
            "symbol": snapshot.symbol,
            "timestamp": snapshot.timestamp.isoformat(),
            "market_open": snapshot.market_open,
            "last_price": snapshot.last_price,
            "equity": snapshot.account.equity,
            "cash": snapshot.account.cash,
            "buying_power": snapshot.account.buying_power,
            "daily_loss": snapshot.account.daily_loss,
            "positions": [
                {"symbol": pos.symbol, "quantity": pos.quantity, "market_value": pos.market_value}
                for pos in snapshot.positions
            ],
            "open_orders": [
                {
                    "symbol": order.symbol,
                    "side": order.side,
                    "quantity": order.quantity,
                    "status": order.status,
                }
                for order in snapshot.open_orders
            ],
        }
