from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from uuid import uuid4

from autopoiesis.coerce import datetime_utc
from autopoiesis.config import is_paper_endpoint
from autopoiesis.models import BROKER_SIDE, ExecutionResult, GuardianResult, JournalEvent, TradeDecision
from autopoiesis.submission_state import SubmissionJournalError, project_submission_state


class AlpacaPaperExecutor:
    def __init__(self, *, client, base_url: str, journal):
        # The same host test config.is_paper_endpoint() applies, so the last gate before
        # `submit_order` cannot be more permissive than the one at start-up. It used to be a
        # second, independent substring check.
        if not is_paper_endpoint(base_url):
            raise ValueError(
                f"AlpacaPaperExecutor requires Alpaca's paper host; got {base_url!r}"
            )
        self.client = client
        self.base_url = base_url
        self.journal = journal

    def execute(
        self,
        decision: TradeDecision,
        guardian_result: GuardianResult,
        *,
        cycle_id: str | None = None,
    ) -> ExecutionResult:
        client_order_id = self.client_order_id(decision, cycle_id=cycle_id) if decision.action != "HOLD" else None

        if not guardian_result.approved:
            return ExecutionResult(
                status="REJECTED",
                order_id=None,
                client_order_id=client_order_id,
                filled_quantity=0,
                message=guardian_result.reason,
            )

        if decision.action == "HOLD":
            return ExecutionResult(status="SKIPPED", order_id=None, client_order_id=None, filled_quantity=0, message="hold")

        try:
            state = project_submission_state(self.journal)
        except SubmissionJournalError as exc:
            return ExecutionResult(
                status="SKIPPED", order_id=None, client_order_id=client_order_id,
                filled_quantity=0, message=f"submission refused: {exc}",
            )
        if state.unresolved:
            unresolved_id = sorted(state.unresolved)[0]
            return ExecutionResult(
                status="SKIPPED", order_id=None, client_order_id=client_order_id,
                filled_quantity=0,
                message=f"submission refused: unresolved broker order {unresolved_id}",
            )

        # The session must still be open when the order is *placed*, not only when the cycle began.
        #
        # Measured 2026-10-20: a cycle whose snapshot was taken at 15:59 placed a day order at
        # 16:01:05, one minute after the close. The Guardian had approved it against a snapshot that
        # said the market was open - the model call in between took the better part of a minute - and
        # the order could never fill: it sat `accepted` until an operator cancelled it, holding the
        # symbol's open-order slot and tripping the conflicting-order guard on the next session.
        #
        # Asked here rather than in the Guardian because this is the only place that can be sure the
        # answer is still true at submit time, and asked before the intent is journalled so that no
        # write-ahead record is left for an order that was never placed.
        if not self._session_is_open():
            return ExecutionResult(
                status="SKIPPED", order_id=None, client_order_id=client_order_id,
                filled_quantity=0,
                message="submission refused: the market is closed at submit time, so a day order "
                        "could not fill",
            )

        identity = {
            "client_order_id": client_order_id,
            "cycle_id": cycle_id,
            "symbol": decision.symbol.upper(),
            "action": decision.action,
            "side": BROKER_SIDE[decision.action],
            "quantity": float(decision.quantity),
            "order_type": "market",
            "time_in_force": "day",
            "strategy_id": decision.strategy_id,
            "paper_only": True,
        }
        self.journal.append_event(_submission_event(
            "ORDER_SUBMISSION_INTENT", identity, status="ACCEPTED",
            message="durable write-ahead order intent",
        ))

        try:
            order = self.client.submit_order(
                symbol=decision.symbol,
                qty=decision.quantity,
                # SHORT is submitted as a sell and COVER as a buy; the decision keeps the
                # intent, which is what the journal and the ledger read.
                side=BROKER_SIDE[decision.action],
                type="market",
                time_in_force="day",
                client_order_id=client_order_id,
            )
        except Exception as exc:
            refused = refusal_status(exc)
            if refused is not None:
                # The broker answered, and the answer was no, so nothing is ambiguous. Recorded as
                # unknown, one refusal blocked every later order and then the next start.
                message = f"broker refused the order (HTTP {refused})"
                self.journal.append_event(_submission_event(
                    "ORDER_SUBMISSION_RESOLVED",
                    {**identity, "order_id": None, "broker_status": "not_placed", "http_status": refused},
                    status="REJECTED", message=message,
                ))
                return ExecutionResult(
                    status="REJECTED", order_id=None, client_order_id=client_order_id,
                    filled_quantity=0, message=message,
                )
            self.journal.append_event(_submission_event(
                "ORDER_SUBMISSION_UNKNOWN",
                {**identity, "exception_type": type(exc).__name__},
                status="FAILED",
                message="broker submit outcome is unknown; lookup by client order ID required",
            ))
            return ExecutionResult(
                status="SUBMISSION_UNKNOWN",
                order_id=None,
                client_order_id=client_order_id,
                filled_quantity=0,
                message="broker submit outcome is unknown; reconciliation required",
            )

        submitted_at = datetime_utc(getattr(order, "submitted_at", None))
        filled_at = datetime_utc(getattr(order, "filled_at", None))
        broker_status = str(getattr(order, "status", "submitted")) or "submitted"
        returned_client_order_id = str(getattr(order, "client_order_id", "") or "")
        order_id = str(getattr(order, "id", "") or "")
        if not order_id or returned_client_order_id != client_order_id:
            self.journal.append_event(_submission_event(
                "ORDER_SUBMISSION_UNKNOWN",
                {
                    **identity,
                    "observed_order_id": order_id or None,
                    "observed_client_order_id": returned_client_order_id or None,
                },
                status="FAILED",
                message="broker response did not confirm the expected order identity",
            ))
            return ExecutionResult(
                status="SUBMISSION_UNKNOWN", order_id=None, client_order_id=client_order_id,
                filled_quantity=0, message="broker response identity is ambiguous; reconciliation required",
            )

        self.journal.append_event(_submission_event(
            "ORDER_SUBMISSION_ACKNOWLEDGED",
            {
                **identity,
                "order_id": order_id,
                "broker_status": broker_status,
            },
            status="SUCCESS",
            message="broker acknowledged the client order ID",
        ))

        return ExecutionResult(
            status="SUBMITTED",
            order_id=order_id,
            client_order_id=client_order_id,
            filled_quantity=float(getattr(order, "filled_qty", 0) or 0),
            filled_avg_price=_float_or_none(getattr(order, "filled_avg_price", None)),
            filled_at=filled_at,
            submitted_at=submitted_at,
            broker_status=broker_status,
            message=broker_status,
        )

    def _session_is_open(self) -> bool:
        """Whether the broker's clock says the session is open, asked at submit time.

        Both branches fail closed. A client that cannot be asked cannot prove the session is open,
        and this is the last gate before an order leaves the process - the loop's snapshot check
        covered the moment the cycle began, which is not the moment the order is placed. A clock that
        raises is treated the same way, for the same reason the scheduler treats an unreadable clock
        as "the market is not known to be open": refusing an order is recoverable on the next cycle,
        and placing one into a closed session is not.

        This started as "no clock method means nothing to check", which was the wrong call: it made
        the gate absent exactly for the clients nobody had verified.
        """
        get_clock = getattr(self.client, "get_clock", None)
        if get_clock is None:
            return False
        try:
            return bool(getattr(get_clock(), "is_open", False))
        except Exception:
            return False

    def client_order_id(self, decision: TradeDecision, *, cycle_id: str | None = None) -> str:
        raw = "|".join(
            [
                cycle_id or "manual",
                decision.symbol,
                decision.action,
                str(decision.quantity),
                decision.strategy_id or "no-strategy",
            ]
        )
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
        return f"autopoiesis-{digest}"


#: Answers that mean the broker read the request and did not take it. Not 408, 409 or any 5xx: after
#: those the order may exist.
REFUSAL_STATUSES = frozenset({400, 401, 403, 404, 422, 429})


def refusal_status(exc: Exception) -> int | None:
    """The HTTP status when the broker definitely refused the order, or None when that is unknown."""
    status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    if status not in REFUSAL_STATUSES or "client_order_id" in str(exc):
        return None  # "client_order_id must be unique" means that an order with this ID exists
    return int(status)


def _submission_event(event_type, payload, *, status, message) -> JournalEvent:
    return JournalEvent(
        event_id=str(uuid4()),
        event_type=event_type,
        timestamp=datetime.now(tz=timezone.utc),
        status=status,
        message=message,
        cycle_id=payload.get("cycle_id"),
        strategy_id=payload.get("strategy_id"),
        payload=payload,
    )


def _float_or_none(value) -> float | None:
    if value is None or value == "":
        return None
    return float(value)

