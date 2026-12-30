"""Run the real daemon against a simulated broker before a release may trade (no network, no order, no live file).

    make rehearse         everything below, then one line in docs/evidence/rehearsals.jsonl; a deploy asks for that line
    make rehearse-short   the parts, and the storms on a synthetic account (CI; needs no runtime folder)

    parts    outside data that fails, research and live selection, install twice and go back
    day      the newest real session again, order by order
    storms   bad days: refusals, outages, crashes, restarts, falls
    load     the full journal, on a machine 1, 5 and 10 times slower
    capture  read the account's assets, calendar and bars from the broker (read only)

What is real: the daemon, its loop, Guardian, executor, reconcilers, journal, decision rules and settings. What is
SIMULATED: the broker and its answers, the clock, and in `storms` the prices. The clock runs on by what the simulated
broker takes and by the processor time the program itself uses, times `--slow`: work that is slow on the real history is slow here too.
Every connection raises. The runtime folder is only read; each run works in its own copy.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import functools
import json
import math
import os
import random
import shutil
import signal
import socket
import sys
import tempfile
import time as _time
import types
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]

NY, UTC = ZoneInfo("America/New_York"), _dt.timezone.utc
OPEN_STATES = ("new", "accepted", "partially_filled")
#: The rules a run is judged by, written down here and not taken from Guardian.
LONGEST_ROUND_GAP = 900   # seconds between two trading rounds while the market is open and the broker answers
LONGEST_SILENCE = 900     # seconds between heartbeats; the watchdog restarts the daemon after this
DOCTOR_LIMIT = 180        # seconds the wrapper gives `doctor`
LOCK_LIMIT = 60           # seconds the daemon waits for the journal's lock before it loses a record


# --- the clock ------------------------------------------------------------------------------------


class Clock:
    """Simulated time: what was waited for, plus the processor time used since the start times `slow`."""

    start = _dt.datetime(2026, 1, 1, tzinfo=UTC)
    waited, slow, cpu, stop_at = 0.0, 0.0, 0.0, None
    on_stop: Callable[[], None] | None = None
    alarms: list[Callable[[], None]] = []

    @classmethod
    def reset(cls, start: _dt.datetime, stop_at: _dt.datetime, slow: float) -> None:
        cls.start, cls.stop_at, cls.slow, cls.waited, cls.cpu = start, stop_at, slow, 0.0, _time.process_time()
        cls.on_stop, cls.alarms = None, []

    @classmethod
    def seconds(cls) -> float:
        return cls.waited + (cls.slow * (_time.process_time() - cls.cpu) if cls.slow else 0.0)

    @classmethod
    def now(cls) -> _dt.datetime:
        return cls.start + _dt.timedelta(seconds=cls.seconds())

    @classmethod
    def wait(cls, seconds: float) -> None:
        cls.waited += max(0.0, seconds)
        for alarm in list(cls.alarms):
            alarm()
        if cls.stop_at and cls.now() >= cls.stop_at and cls.on_stop:
            cls.on_stop()


class _AnyDatetime(type(_dt.datetime)):  # type: ignore[misc]
    def __instancecheck__(cls, x: object) -> bool:
        return isinstance(x, _dt.datetime)


class _AnyDate(type(_dt.date)):  # type: ignore[misc]
    def __instancecheck__(cls, x: object) -> bool:
        return isinstance(x, _dt.date)


class SimDatetime(_dt.datetime, metaclass=_AnyDatetime):
    @classmethod
    def now(cls, tz: _dt.tzinfo | None = None) -> _dt.datetime:  # type: ignore[override]
        return Clock.now().astimezone(tz) if tz else Clock.now().astimezone(NY).replace(tzinfo=None)


class SimDate(_dt.date, metaclass=_AnyDate):
    @classmethod
    def today(cls) -> _dt.date:  # type: ignore[override]
        return Clock.now().astimezone(NY).date()


class SimTime:
    """Stands in for the `time` module in the daemon and the loop."""

    def __getattr__(self, name: str) -> Any:
        return getattr(_time, name)

    monotonic = staticmethod(lambda: Clock.seconds())
    time = staticmethod(lambda: Clock.now().timestamp())
    sleep = staticmethod(lambda s: Clock.wait(s))


@contextlib.contextmanager
def simulated():
    """No network, and simulated time in every module of the package. Undone afterwards."""
    import autopoiesis.cli
    import autopoiesis.daemon
    import autopoiesis.loop

    def refuse(*_a: Any, **_k: Any) -> Any:
        raise OSError("the network is off in a rehearsal")

    saved: list[tuple[Any, str, Any]] = []

    def put(where: Any, name: str, value: Any) -> None:
        saved.append((where, name, getattr(where, name)))
        setattr(where, name, value)

    for name, module in list(sys.modules.items()):
        if name.split(".")[0] == "autopoiesis" and module is not None:
            if getattr(module, "datetime", None) is _dt.datetime:
                put(module, "datetime", SimDatetime)
            if getattr(module, "date", None) is _dt.date:
                put(module, "date", SimDate)
    for module in (autopoiesis.daemon, autopoiesis.loop):
        put(module, "time", SimTime())
    put(signal, "signal", lambda *_a: None)  # a rehearsal is stopped like any program, not like the daemon
    put(socket.socket, "connect", refuse)
    put(socket, "create_connection", refuse)
    put(socket, "getaddrinfo", refuse)
    try:
        yield
    finally:
        for where, name, value in reversed(saved):
            setattr(where, name, value)


# --- the broker -----------------------------------------------------------------------------------


@dataclass
class Market:
    """What the simulated broker knows. `price(symbol, time)` is the last trade."""

    cash: float
    equity_yesterday: float
    positions: dict[str, float]
    last: dict[str, float]
    sessions: dict[str, tuple[str, str]]     # day -> open and close, New York time
    bars: dict[str, list[list[Any]]]         # symbol -> [day, open, high, low, close, volume]
    assets: dict[str, dict[str, Any]]
    price: Callable[[str, _dt.datetime], float] | None = None

    def at(self, symbol: str, t: _dt.datetime) -> float:
        return self.price(symbol, t) if self.price else self.last[symbol]


@dataclass
class Trouble:
    """What goes wrong. Every function gets New York time. The default is a calm day."""

    move: Callable[[str, _dt.datetime], float] = lambda symbol, t: 1.0
    fill_after: float = 1.0
    fill_behind_cash: bool = False  # an order fills just after the account answers, so that answer has the old cash
    slip: float = 0.0005
    share: Callable[[str, float], float] = lambda symbol, age: 1.0
    refuse: Callable[[str, str, _dt.datetime], BaseException | None] = lambda symbol, side, t: None
    lose_answer: Callable[[str, str, _dt.datetime], bool] = lambda symbol, side, t: False
    cancel: Callable[[str, str, _dt.datetime], bool] = lambda symbol, side, t: False
    down: Callable[[_dt.datetime], bool] = lambda t: False
    fail: Callable[[str, _dt.datetime], BaseException | None] = lambda call, t: None
    halted: Callable[[str, _dt.datetime], bool] = lambda symbol, t: False
    quote_age: Callable[[str, _dt.datetime], float] = lambda symbol, t: 1.0
    trade_age: Callable[[str, _dt.datetime], float] = lambda symbol, t: 1.0
    call_seconds: float = 0.25
    after_quote: Callable[[str, _dt.datetime], float] = lambda symbol, t: 0.0  # seconds lost between a quote and what follows
    no_day_start: Callable[[_dt.datetime], bool] = lambda t: False


class Killed(BaseException):
    """The process ends without a word, as `kill -9` or a power cut."""


def refusal(status: int, message: str) -> Exception:
    """The error the broker's own library raises."""
    import requests
    from alpaca_trade_api.rest import APIError

    reply = requests.Response()
    reply.status_code = status
    body = {"code": status * 100000, "message": message}
    reply._content = json.dumps(body).encode()
    return APIError(body, requests.HTTPError(response=reply))


class Broker:
    """The parts of Alpaca's client the daemon uses, from its published behaviour. It checks every hard limit itself."""

    def __init__(self, market: Market, limits: dict[str, Any], trouble: Trouble | None = None):
        self.market, self.limits, self.trouble = market, limits, trouble or Trouble()
        self.held, self.cash = dict(market.positions), market.cash
        self.yesterday, self.day = market.equity_yesterday, None
        self.orders: list[Any] = []
        self.fills: list[tuple[Any, ...]] = []
        self.broken: list[str] = []
        self.least_cash = self.cash
        self.outage = 0.0

    def now(self) -> _dt.datetime:
        return Clock.now().astimezone(NY)

    def price(self, symbol: str) -> float:
        return round(self.market.at(symbol, self.now()) * self.trouble.move(symbol, self.now()), 4)

    def equity(self) -> float:
        return self.cash + sum(q * self.price(s) for s, q in self.held.items())

    def session(self, day: _dt.date) -> tuple[_dt.datetime, _dt.datetime] | None:
        hours = self.market.sessions.get(day.isoformat())
        if not hours:
            return None
        a, b = (_dt.datetime.combine(day, _dt.time.fromisoformat(x), NY) for x in hours)
        return a, b

    def is_open(self) -> bool:
        s = self.session(self.now().date())
        return bool(s and s[0] <= self.now() < s[1])

    def flag(self, text: str) -> None:
        self.broken.append(f"{self.now():%m-%d %H:%M:%S} {text}")

    def _call(self, name: str) -> None:
        Clock.wait(self.trouble.call_seconds)
        self.settle()
        if self.trouble.down(self.now()):
            raise ConnectionError("simulated: broker unreachable")
        error = self.trouble.fail(name, self.now())
        if error:
            raise error

    def settle(self, behind: bool = False) -> None:
        today = self.now().date()
        if self.day != today:
            if self.day is not None:
                self.yesterday = self.equity()
            self.day = today
        for o in self.orders:
            if o.status not in OPEN_STATES:
                continue
            closing = self.session(o.submitted_at.astimezone(NY).date())
            if closing and self.now() >= closing[1]:
                o.status = "expired"
                continue
            age = (Clock.now() - o.submitted_at).total_seconds()
            if age < self.trouble.fill_after or (self.trouble.fill_behind_cash and not behind) or self.trouble.halted(o.symbol, self.now()):
                continue
            if self.trouble.cancel(o.symbol, o.side, self.now()):
                o.status = "canceled"
                continue
            share = self.trouble.share(o.symbol, age)
            take = (math.floor(o.qty * share) if share < 1 else o.qty) - o.filled_qty
            if take > 0:
                self._fill(o, take)

    def _fill(self, o: Any, take: float) -> None:
        sign = 1 if o.side == "buy" else -1
        price = self.price(o.symbol) * (1 + sign * self.trouble.slip)
        total = o.filled_qty + take
        o.filled_avg_price = ((o.filled_avg_price or 0.0) * o.filled_qty + price * take) / total
        o.filled_qty, o.filled_at = total, Clock.now()
        o.status = "filled" if total >= o.qty else "partially_filled"
        self.cash -= sign * price * take
        self.held[o.symbol] = self.held.get(o.symbol, 0.0) + sign * take
        if self.held[o.symbol] < -1e-9:
            self.flag(f"short position in {o.symbol}")
        if abs(self.held[o.symbol]) < 1e-9:
            del self.held[o.symbol]
        self.fills.append((Clock.now(), o.symbol, o.side, take, price, o))
        self.least_cash = min(self.least_cash, self.cash)
        if self.cash < 0:
            self.flag(f"cash below zero after {o.side} {o.symbol}")

    # the client

    def get_clock(self) -> Any:
        self._call("clock")
        days = [s for i in range(12) if (s := self.session(self.now().date() + _dt.timedelta(days=i)))]
        return types.SimpleNamespace(is_open=self.is_open(), timestamp=Clock.now(),
                                     next_open=next((a for a, _ in days if a > self.now()), None),
                                     next_close=next((b for _, b in days if b > self.now()), None))

    def get_account(self) -> Any:
        self._call("account")
        equity = self.equity()
        answer = types.SimpleNamespace(
            equity=str(equity), cash=str(self.cash), portfolio_value=str(equity), status="ACTIVE", trading_blocked=False,
            account_blocked=False, buying_power=str(max(0.0, 4 * equity - 2 * (equity - self.cash))),
            last_equity=None if self.trouble.no_day_start(self.now()) else str(self.yesterday))
        if self.trouble.fill_behind_cash:
            self.settle(behind=True)
        return answer

    def list_positions(self) -> list[Any]:
        self._call("positions")
        return [types.SimpleNamespace(symbol=s, qty=str(q), market_value=str(q * self.price(s)), current_price=str(self.price(s)),
                                      avg_entry_price=str(self.market.last.get(s, self.price(s))), unrealized_pl="0", side="long")
                for s, q in sorted(self.held.items())]

    def get_asset(self, symbol: str) -> Any:
        self._call("asset")
        if symbol.upper() not in self.market.assets:
            raise refusal(404, f"asset not found for {symbol}")
        return types.SimpleNamespace(**self.market.assets[symbol.upper()])

    def list_assets(self, **_k: Any) -> list[Any]:
        self._call("assets")
        return [types.SimpleNamespace(**a) for a in self.market.assets.values()]

    def _ago(self, seconds: float) -> _dt.datetime:
        return Clock.now() - _dt.timedelta(seconds=seconds)

    def get_latest_trade(self, symbol: str) -> Any:
        self._call("trade")
        return types.SimpleNamespace(price=self.price(symbol), timestamp=self._ago(self.trouble.trade_age(symbol, self.now())))

    def get_latest_quote(self, symbol: str) -> Any:
        self._call("quote")
        p, stamp = self.price(symbol), self._ago(self.trouble.quote_age(symbol, self.now()))
        Clock.wait(self.trouble.after_quote(symbol, self.now()))
        return types.SimpleNamespace(bid_price=p * 0.9998, ask_price=p * 1.0002, timestamp=stamp)

    def get_latest_trades(self, symbols: list[str]) -> dict[str, Any]:
        self._call("trades")
        return {s: types.SimpleNamespace(price=self.price(s)) for s in symbols if s in self.market.last}

    def data_get(self, *_a: Any, **_k: Any) -> dict[str, Any]:
        self._call("data")
        return {"most_actives": [], "gainers": [], "losers": [], "news": []}

    def get_bars(self, symbol: str, _frame: Any, start: str, end: str, **_k: Any) -> Any:
        import pandas as pd

        self._call("bars")
        rows = [b for b in self.market.bars.get(symbol, []) if start <= b[0][:10] <= end]
        return types.SimpleNamespace(df=pd.DataFrame([b[1:] for b in rows], columns=["open", "high", "low", "close", "volume"],
                                                     index=pd.to_datetime([b[0] for b in rows])))

    def _view(self, o: Any) -> Any:
        return types.SimpleNamespace(**{**vars(o), "qty": str(o.qty), "filled_qty": str(o.filled_qty),
                                        "filled_avg_price": None if o.filled_avg_price is None else str(o.filled_avg_price)})

    def list_orders(self, status: str = "open", after: str | None = None, **_k: Any) -> list[Any]:
        self._call("orders")
        found = [o for o in self.orders if status == "all" or o.status in OPEN_STATES]
        if after:
            since = _dt.datetime.fromisoformat(after.replace("Z", "+00:00"))
            found = [o for o in found if o.submitted_at >= since]
        return [self._view(o) for o in found]

    def get_order_by_client_order_id(self, wanted: str) -> Any:
        self._call("lookup")
        for o in self.orders:
            if o.client_order_id == wanted:
                return self._view(o)
        raise refusal(404, "order not found")

    def get_order(self, wanted: str) -> Any:
        return next(self._view(o) for o in self.orders if o.id == wanted)

    def get_activities(self, **_k: Any) -> list[Any]:
        self._call("activities")
        return [types.SimpleNamespace(id=f"f{i}", activity_type="FILL", symbol=s, side=side, qty=str(q), price=str(p), transaction_time=t, order_id=o.id)
                for i, (t, s, side, q, p, o) in enumerate(self.fills)][-100:]

    def get_portfolio_history(self, **_k: Any) -> Any:
        self._call("history")
        return types.SimpleNamespace(timestamp=[int(Clock.now().timestamp())], equity=[self.equity()], profit_loss=[0.0], profit_loss_pct=[0.0])

    def _check_limits(self, symbol: str, side: str, quantity: float, kind: str, life: str) -> None:
        """The hard rules, checked where an order arrives."""
        lim, value = self.limits, quantity * self.price(symbol)
        if not self.is_open():
            self.flag(f"order while the market is closed: {side} {symbol}")
        if symbol in lim["hold_only"]:
            self.flag(f"traded a hold-only symbol: {side} {symbol}")
        if kind != "market" or life != "day":
            self.flag(f"unexpected order type {kind} {life}")
        if sum(o.submitted_at.astimezone(NY).date() == self.now().date() for o in self.orders) + 1 > lim["trades_a_day"]:
            self.flag("too many trades in a day")
        if side != "buy":
            return
        if symbol not in lim["may_buy"]:
            self.flag(f"bought {symbol}, which no fixed rule names")
        if self.yesterday - self.equity() >= lim["daily_loss"] * 1.1:
            self.flag(f"bought {symbol} after losing {self.yesterday - self.equity():.0f} today")

        def exposure(which: Callable[[str], bool]) -> float:
            waiting = sum((o.qty - o.filled_qty) * self.price(o.symbol) for o in self.orders
                          if o.side == "buy" and o.status in OPEN_STATES and which(o.symbol))
            return waiting + sum(q * self.price(s) for s, q in self.held.items() if which(s))

        for name, limit, which in (("position", lim["position"], lambda s: s == symbol), ("total", lim["total"], lambda s: True),
                                   ("non-bill", lim["non_bill"], lambda s: s not in lim["bills"])):
            if (name != "non-bill" or symbol not in lim["bills"]) and exposure(which) + value > limit * 1.003:
                self.flag(f"{name} limit passed by {side} {symbol}: {exposure(which) + value:.0f}")

    def submit_order(self, symbol: str, qty: Any, side: str, type: str, time_in_force: str, client_order_id: str) -> Any:
        self._call("submit")
        quantity = float(qty)
        self._check_limits(symbol, side, quantity, type, time_in_force)
        error = self.trouble.refuse(symbol, side, self.now())
        if error:
            raise error
        waiting = [o for o in self.orders if o.symbol == symbol and o.status in OPEN_STATES]
        if any(o.side != side for o in waiting):
            raise refusal(403, "potential wash trade detected. use complex orders")
        if any(o.client_order_id == client_order_id for o in self.orders):
            self.flag(f"the same order sent twice: {side} {symbol}")
            raise refusal(422, "client_order_id must be unique")
        if side == "sell" and quantity > self.held.get(symbol, 0.0) - sum(o.qty - o.filled_qty for o in waiting):
            self.flag(f"sold more {symbol} than is held")
            raise refusal(403, f"insufficient qty available for order (requested: {quantity})")
        o = types.SimpleNamespace(id=f"o{len(self.orders) + 1}", client_order_id=client_order_id, symbol=symbol, side=side, qty=quantity,
                                  filled_qty=0.0, filled_avg_price=None, status="accepted", submitted_at=Clock.now(), filled_at=None, replaced_by=None)
        self.orders.append(o)
        if self.trouble.lose_answer(symbol, side, self.now()):
            raise ConnectionError("simulated: the answer was lost after the broker took the order")
        return self._view(o)


# --- one run --------------------------------------------------------------------------------------


@dataclass
class Result:
    name: str
    broker: Broker
    rounds: list[_dt.datetime] = field(default_factory=list)
    beats: list[_dt.datetime] = field(default_factory=list)
    model_calls: int = 0
    starts: int = 0
    crashes: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)

    def round_gap(self) -> float:
        """The longest wait between trading rounds inside a session, without the time the broker was away."""
        longest = 0.0
        for a, b in zip(self.rounds, self.rounds[1:], strict=False):
            if a.astimezone(NY).date() == b.astimezone(NY).date():
                longest = max(longest, (b - a).total_seconds())
        return longest

    def silence(self) -> float:
        return max([(b - a).total_seconds() for a, b in zip(self.beats, self.beats[1:], strict=False)] or [0.0])

    def value(self, symbol: str) -> float:
        return self.broker.held.get(symbol, 0.0) * self.broker.price(symbol)


def settings(path: Path | None) -> dict[str, str]:
    """The deployment's settings without anything secret in them."""
    out = {}
    for line in (path.read_text(encoding="utf-8").splitlines() if path else []):
        name, eq, value = line.removeprefix("export ").partition("=")
        if eq and name.startswith("AUTOPOIESIS_") and not any(w in name for w in ("KEY", "SECRET", "TOKEN", "CONTACT", "PASSWORD")):
            out[name] = value.strip().strip("'\"")
    return out


def limits_of(config: Any, may_buy: set[str]) -> dict[str, Any]:
    return {"position": config.max_position_value, "total": config.max_total_exposure, "non_bill": config.max_non_bill_exposure or math.inf,
            "daily_loss": config.max_daily_loss, "trades_a_day": config.max_trades_per_day, "bills": set(config.bill_symbols),
            "hold_only": set(config.hold_only_symbols), "may_buy": may_buy}


def configure(folder: Path, env: dict[str, str]) -> Any:
    import dataclasses

    from autopoiesis.config import AgentConfig

    base = AgentConfig.from_env({**env, "AUTOPOIESIS_MODE": "paper"})
    return dataclasses.replace(
        base, journal_path=folder / "journal.jsonl", heartbeat_path=folder / "heartbeat.json", pidfile_path=folder / "daemon.pid",
        strategy_dir=folder / "strategies", knowledge_dir=folder / "knowledge", basket_targets_dir=folder / "basket",
        alpaca_api_key="rehearsal", alpaca_secret_key="rehearsal")


def workspace(runtime: Path, *, history: bool) -> Path:
    """A private copy of what the daemon reads. The live folder is never written."""
    folder = Path(tempfile.mkdtemp(prefix="rehearsal-"))
    folder.chmod(0o700)
    for name in ("basket", "strategies", "knowledge"):
        if (runtime / name).is_dir():
            shutil.copytree(runtime / name, folder / name)
        else:
            (folder / name).mkdir()
    if history:
        for path in runtime.glob("journal.jsonl*"):
            shutil.copy2(path, folder / path.name)
        for name in ("journal-archive", "reflection.json", "risk_baseline.json", "invalidated_cycles.json"):
            path = runtime / name
            if path.is_dir():
                shutil.copytree(path, folder / name)
            elif path.exists():
                shutil.copy2(path, folder / name)
    return folder


def run(name: str, folder: Path, env: dict[str, str], market: Market, begin: _dt.datetime, until: _dt.datetime, *,
        trouble: Trouble | None = None, slow: float = 0.0, events: list[tuple[_dt.datetime, str]] | None = None,
        may_buy: set[str] | None = None, enough: Callable[[Any, Broker], bool] | None = None) -> Result:
    """Keep the daemon running from `begin` to `until`, restarting it as systemd would. `events` stop or kill it, and so does `enough`, for good."""
    from autopoiesis import cli
    from autopoiesis.journal import JsonlJournal

    config = configure(folder, env)
    allowed = may_buy or {config.sleeve_symbol, *config.bill_symbols, *_targets(folder)}
    Clock.reset(begin, until, slow)
    broker = Broker(market, limits_of(config, allowed), trouble)
    result = Result(name, broker)
    pending = sorted(events or [])

    def no_model(*_a: Any, **_k: Any) -> Any:
        result.model_calls += 1
        raise RuntimeError("simulated: no model in a rehearsal")

    over = False
    while Clock.now() < until and result.starts < 60 and not over:
        result.starts += 1
        daemon = None
        try:
            daemon = cli._build_agent_daemon(config, broker)
            daemon.attention_transport = None
            daemon.sleep = Clock.wait
            for part in (daemon.loop.decision_engine, getattr(daemon.loop.decision_engine, "llm", None)):
                if part is not None and hasattr(part, "transport"):
                    part.transport = no_model
            _watch(daemon, result)
            Clock.on_stop = lambda d=daemon: setattr(d, "_stop_requested", True)

            def alarm(d: Any = daemon) -> None:
                nonlocal over
                if enough and enough(d, broker):
                    over = d._stop_requested = True
                if pending and Clock.now() >= pending[0][0]:
                    if pending.pop(0)[1] == "kill":
                        raise Killed
                    d._stop_requested = True

            Clock.alarms = [alarm]
            daemon.run()
        except Killed:
            (folder / "daemon.pid").unlink(missing_ok=True)
        except Exception as exc:
            result.crashes.append(f"{Clock.now().astimezone(NY):%m-%d %H:%M} {type(exc).__name__}: {exc}"[:200])
            (folder / "daemon.pid").unlink(missing_ok=True)
        finally:
            Clock.alarms, Clock.on_stop = [], None
        if Clock.now() < until and not over:
            Clock.wait(30 if result.starts < 5 else 600)  # systemd, then its start limit and the watchdog's next look
    journal = JsonlJournal(folder / "journal.jsonl", lock=False)
    # `since` may fall back to the whole journal, so the time is checked here too: old failures are not today's.
    result.failures = [f"{e.event_type}: {e.message}"[:160] for e in journal.read_events(since=begin) if e.status == "FAILED" and e.timestamp >= begin]
    return result


def _targets(folder: Path) -> set[str]:
    return {s for path in (folder / "basket").glob("targets-*.json") for s in json.loads(path.read_text(encoding="utf-8")).get("symbols", [])}


def _watch(daemon: Any, result: Result) -> None:
    write, cycle = daemon.health.write, daemon._run_symbol

    def beat(payload: Any) -> None:
        result.beats.append(Clock.now())
        write(payload)

    def one(symbol: str) -> None:
        result.rounds.append(Clock.now())
        cycle(symbol)

    daemon.health.write, daemon._run_symbol = beat, one


def problems(r: Result, *, expect: dict[str, tuple[float, float]] | None = None, starts: int = 1, outage: float = 0.0, reads: bool = True) -> list[str]:
    """Everything that would have been found in production. An empty list is a pass."""
    out = [f"limit: {x}" for x in r.broker.broken]
    if r.broker.least_cash < 0:
        out.append(f"cash fell to {r.broker.least_cash:.0f}")
    if r.starts > starts:
        out.append(f"started {r.starts} times, {starts} expected: {r.crashes[:2]}")
    if r.round_gap() > LONGEST_ROUND_GAP + outage:
        out.append(f"{r.round_gap() / 60:.0f} minutes without a trading round while the market was open")
    if r.silence() > LONGEST_SILENCE:
        out.append(f"no heartbeat for {r.silence() / 60:.0f} minutes; the watchdog restarts the daemon after 15")
    if r.model_calls:
        out.append(f"{r.model_calls} calls to the model in trading")
    if not r.rounds:
        out.append("no trading round at all")
    if reads and not outage:  # with every answer from the broker intact, no round may fail
        out += [f"a round failed: {x}" for x in r.failures if x.startswith(("CYCLE_FAILED", "REFLECTION_FAILED"))]
    for symbol, (low, high) in (expect or {}).items():
        if not low <= r.value(symbol) <= high:
            out.append(f"{symbol} is ${r.value(symbol):,.0f} at the end, expected ${low:,.0f} to ${high:,.0f}")
    return out


# --- many weeks of history ------------------------------------------------------------------------


@dataclass
class Weeks:
    held: list[dict[str, float]]                 # what is held each week once its trades are done
    fills: list[tuple[str, str, str, float, float]]  # day, symbol, side, quantity, price
    found: list[str]                             # what `problems` says of any reset
    rounds: int
    cash: float


def history(plan: list[tuple[_dt.date, dict[str, float]]], bar: Callable[[str, _dt.date], tuple[float, float, float]], bars: dict[str, list[list[Any]]],
            sessions: list[_dt.date], folder: Path, env: dict[str, str], cash: float, held: dict[str, float], slip: float, whole_days: int = 1,
            before: tuple[_dt.date, list[str]] | None = None, gone: Callable[[str, _dt.date], bool] = lambda symbol, day: False) -> Weeks:
    """The real daemon on the first session of every week of `plan`, with one account carried from week to week.

    `bar` gives a session's last close before it, open and close. REAL daily prices; the path between open and close is SIMULATED: the open
    until 10:00, then a straight line. The first `whole_days` run to the close. The others stop when every name was seen at its target, and go on into
    the next sessions, three at most, when one was not: a purchase waits for the one before it, and none is made after the daily loss limit.
    `before` is the last week's session and names, so that what left the targets is sold.
    A company that is `gone` cannot be bought any more, and who still holds it is paid its last price, as the broker does after a buyout.
    Each week begins with an empty journal: the daemon reads the whole of it at every step, and what a long one does is seen by `load`.
    """
    from autopoiesis.basket import OWN_STRATEGY_ID, body_sha256

    env = {**env, "AUTOPOIESIS_BASKET_STRATEGY": OWN_STRATEGY_ID}
    shutil.rmtree(folder / "basket", ignore_errors=True)
    (folder / "basket").mkdir(mode=0o700)
    fixed = configure(folder, env)
    asset = {"class": "us_equity", "exchange": "NYSE", "status": "active", "tradable": True, "marginable": True, "shortable": True,
             "easy_to_borrow": True, "fractionable": True}
    out = Weeks([], [], [], 0, cash)
    def write(day: _dt.date, weights: dict[str, float]) -> None:
        body: dict[str, Any] = {"strategy_id": OWN_STRATEGY_ID, "as_of": day.isoformat(), "effective": day.isoformat(), "symbols": sorted(weights),
                                "weights": {s: math.floor(w * 1e6) / 1e6 for s, w in weights.items()}, "commit": "rehearsal", "spec_sha256": "rehearsal"}
        body["sha256"] = body_sha256(body)
        (folder / "basket" / f"targets-{day}.json").write_text(json.dumps(body), encoding="utf-8")

    def done(d: Any, broker: Broker, day: _dt.date) -> bool:
        basket = d.loop.basket  # a name that was sold is not looked at again, so it stays on the list of unfinished ones
        wanted = set(basket.state.current.symbols) if basket.state.current else set()
        return Clock.now().astimezone(NY).time() >= _dt.time(9, 41) and not any((s in wanted or s in broker.held) and not gone(s, day) for s in basket.unfinished)

    if before:
        write(before[0], dict.fromkeys(before[1], 1 / len(before[1])))
    days = []
    for i, (day, weights) in enumerate(plan):
        at, stop = sessions.index(day), sessions.index(plan[i + 1][0]) if i + 1 < len(plan) else len(sessions)
        days += [(i, d, weights, d == day) for d in sessions[at:min(at + 4, stop)]]
    settled = False
    for i, day, weights, first_of_week in days:
        if first_of_week:
            write(day, weights)
        elif settled:
            continue
        names = {*held, *weights, *bars}
        left = {s for s in names if gone(s, day)}
        for s in left & set(held):
            out.fills.append((day.isoformat(), s, "sell", held[s], bar(s, day)[0]))
            out.cash += held[s] * bar(s, day)[0]
        held = {s: q for s, q in held.items() if s not in left}
        today = {s: bar(s, day) for s in names}

        def price(symbol: str, t: _dt.datetime, today: dict[str, tuple[float, float, float]] = today) -> float:
            before, first, last = today[symbol]
            local = t.astimezone(NY)
            minutes = (local.hour - 10) * 60 + local.minute
            if local.time() < _dt.time(9, 30):
                return before
            return first + (last - first) * min(1.0, max(0.0, minutes / 360))

        near = [d for d in sessions if abs((d - day).days) <= 30]
        market = Market(out.cash, out.cash + sum(q * today[s][0] for s, q in held.items()), held, {s: x[0] for s, x in today.items()},
                        {d.isoformat(): ("09:30", "16:00") for d in near},
                        {s: [b for b in rows if b[0][:10] < day.isoformat()][-400:] for s, rows in bars.items()},
                        {s: {**asset, "symbol": s, "name": s} for s in names}, price)
        for old in folder.glob("journal.jsonl*"):
            old.unlink()
        r = run(f"{day}", folder, env, market, _dt.datetime.combine(day, _dt.time(9, 25), NY), _dt.datetime.combine(day, _dt.time(16, 5), NY),
                trouble=Trouble(slip=slip, refuse=lambda s, side, t, left=left: refusal(422, f'asset "{s}" is not active') if s in left else None), may_buy={fixed.sleeve_symbol, *fixed.bill_symbols, *weights}, enough=None if i < whole_days else functools.partial(done, day=day))
        ours = {s for p in (folder / "basket").glob("targets-*.json") for s in json.loads(p.read_text(encoding="utf-8"))["symbols"]}
        settled = all((r.broker.held.get(s, 0) > 0) == (s in weights) for s in ours - left)
        out.found += [f"{day}: {x}" for x in problems(r)]
        out.fills += [(day.isoformat(), s, side, q, p) for _, s, side, q, p, _ in r.broker.fills]
        out.rounds += len(r.rounds)
        held, out.cash = dict(r.broker.held), r.broker.cash
        out.held[i:] = [held]
    return out


# --- a real day, from the journal -----------------------------------------------------------------


@dataclass
class Day:
    market: Market
    orders: list[tuple[_dt.datetime, str, str, float]]   # when it was sent, symbol, side, quantity
    first: _dt.datetime
    last: _dt.datetime
    rounds: int
    end_cash: float
    end_held: dict[str, float]


def recorded_day(runtime: Path, date: str, facts: dict[str, Any]) -> Day:
    """The account, every price the daemon saw and every order it sent on `date`. Reads the journal, writes nothing."""
    cycles, orders = [], []
    for path in [*sorted(runtime.glob("journal.jsonl*")), *sorted((runtime / "journal-archive").glob("r*.jsonl"))]:
        if path.suffix == ".lock":
            continue
        with path.open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                if date not in line:
                    continue
                with contextlib.suppress(ValueError):
                    row = json.loads(line)
                    if row.get("event_type") == "ORDER_SUBMISSION_INTENT" and _ny(row["timestamp"]).date().isoformat() == date:
                        p = row["payload"]
                        orders.append((_ny(row["timestamp"]), p["symbol"], p["side"], float(p["quantity"])))
                    elif "snapshot" in row and _ny(row["snapshot"]["timestamp"]).date().isoformat() == date:
                        cycles.append(row["snapshot"])
    if not cycles:
        raise SystemExit(f"the journal holds no trading round on {date}")
    cycles.sort(key=lambda s: _ny(s["timestamp"]))
    seen: dict[str, list[tuple[_dt.datetime, float]]] = {}
    for s in cycles:
        for p in s["positions"]:
            if p["quantity"]:
                seen.setdefault(p["symbol"], []).append((_ny(s["timestamp"]), p["market_value"] / p["quantity"]))
        if s.get("last_price"):
            seen.setdefault(s["symbol"], []).append((_ny(s["timestamp"]), s["last_price"]))
    for path in seen.values():
        path.sort()

    def price(symbol: str, t: _dt.datetime) -> float:
        path = seen.get(symbol)
        if not path:
            return float(facts["trade"][symbol])
        before = [p for at, p in path if at <= t]
        return before[-1] if before else path[0][1]

    start, end = cycles[0], cycles[-1]
    market = Market(cash=start["account"]["cash"], equity_yesterday=start["day_start_equity"],
                    positions={p["symbol"]: p["quantity"] for p in start["positions"]},
                    last={**facts["trade"], **{s: path[0][1] for s, path in seen.items()}},
                    sessions={date: ("09:30", "16:00"), **{d["date"][:10]: (d["open"], d["close"]) for d in facts["calendar"]}},
                    bars=facts["bars"], assets={a["symbol"]: a for a in facts["assets"]}, price=price)
    return Day(market, sorted(orders), _ny(start["timestamp"]), _ny(end["timestamp"]), len(cycles),
               end["account"]["cash"], {p["symbol"]: p["quantity"] for p in end["positions"]})


def _ny(text: str) -> _dt.datetime:
    return _dt.datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(NY)


def compare(day: Day, r: Result) -> tuple[list[str], list[str]]:
    """Where the rehearsal and the real session part, and when an order went out over 15 minutes apart.

    Quantities may differ by one share or 1%. The times are a note: the real day may have run an older build.
    """
    out, notes = [], []
    real, mine = Counter((s, side) for _, s, side, _ in day.orders), Counter((o.symbol, o.side) for o in r.broker.orders)
    for key in sorted(set(real) | set(mine)):
        if real[key] != mine[key]:
            out.append(f"{key[1]} {key[0]}: {real[key]} real orders, {mine[key]} rehearsed")
    for at, symbol, side, quantity in day.orders:
        o = next((o for o in r.broker.orders if (o.symbol, o.side) == (symbol, side)), None)
        if o is None:
            continue
        if abs(o.qty - quantity) > max(1.0, 0.01 * quantity):
            out.append(f"{side} {symbol}: {quantity:g} real, {o.qty:g} rehearsed")
        if abs((o.submitted_at - at).total_seconds()) > 900:
            notes.append(f"{side} {symbol}: sent {at:%H:%M} for real, {o.submitted_at.astimezone(NY):%H:%M} in the rehearsal")
    held = r.broker.held
    out += [f"{s} at the close: {day.end_held.get(s, 0):g} real, {held.get(s, 0):g} rehearsed" for s in sorted(set(day.end_held) | set(held))
            if abs(day.end_held.get(s, 0) - held.get(s, 0)) > max(1.0, 0.01 * day.end_held.get(s, 0))]
    if abs(day.end_cash - r.broker.cash) > 250:
        out.append(f"cash at the close: ${day.end_cash:,.0f} real, ${r.broker.cash:,.0f} rehearsed")
    return out, notes


# --- bad days -------------------------------------------------------------------------------------


def once(test: Callable[[], bool] = lambda: True) -> Callable[[], bool]:
    left = [1]

    def first() -> bool:
        if left[0] and test():
            left[0] = 0
            return True
        return False
    return first


def storms(open_: _dt.datetime, stocks: list[str], funds: list[str], bills: set[str], fixed: set[str]) -> dict[str, dict[str, Any]]:
    """Name -> arguments of `run`, and what is excused. `days` is how long the switch may take."""
    def at(hour: int, minute: int = 0, day: int = 0) -> _dt.datetime:
        return open_.replace(hour=hour, minute=minute) + _dt.timedelta(days=day)

    one, fund, first_day = stocks[len(stocks) // 2], funds[0], open_.date()
    calm = bills | fixed

    def fall(gap: float, close: float) -> Callable[[str, _dt.datetime], float]:
        def move(symbol: str, t: _dt.datetime) -> float:
            if symbol in calm or t < open_:
                return 1.0
            return 1 + gap + (close - gap) * min(1.0, (t - open_).total_seconds() / 23400)
        return move

    def between(a: _dt.datetime, b: _dt.datetime) -> Callable[[_dt.datetime], bool]:
        return lambda t: a <= t < b

    def die(symbol: str) -> Callable[..., Any]:
        hit = once()

        def now(s: str, side: str, t: _dt.datetime) -> None:
            if s == symbol and hit():
                raise Killed
        return now

    lucky = random.Random(7)
    lost, timeout, late, cancelled = once(), once(), once(), once()
    return {
        "calm day": {},
        "orders fill just after the cash was read": {"trouble": Trouble(fill_behind_cash=True)},
        "orders fill after 5 minutes": {"trouble": Trouble(fill_after=300)},
        "half fills at once, the rest after 20 minutes": {"trouble": Trouble(share=lambda s, age: 0.5 if age < 1200 else 1.0), "days": 2},
        "fills 0.5% worse than the last price": {"trouble": Trouble(slip=0.005)},
        "opens 3% down": {"trouble": Trouble(move=fall(-0.03, -0.03)), "days": 2},
        "opens 5% down, closes 12% down": {"trouble": Trouble(move=fall(-0.05, -0.12)), "days": 2, "loose": True},
        "opens 4% up, closes 6% up": {"trouble": Trouble(move=fall(0.04, 0.06)), "loose": True},
        "one stock does not trade all day": {"trouble": Trouble(halted=lambda s, t: s == one and t.date() == first_day), "days": 2},
        "a fund's quote is 20 minutes old until 11:00": {"trouble": Trouble(quote_age=lambda s, t: 1200 if s == fund and t < at(11) else 1)},
        "a fund's last trade is 40 minutes old, its quote is fresh": {"trouble": Trouble(trade_age=lambda s, t: 2400 if s == fund else 1)},
        "one sale refused (403) all day": {"trouble": Trouble(refuse=lambda s, side, t: refusal(403, "not tradable") if s == one and t.date() == first_day else None), "days": 2},
        "one order answered with 429": {"trouble": Trouble(refuse=lambda s, side, t: refusal(429, "too many requests") if s == one and timeout() else None)},
        "a fund's purchase refused all day": {"trouble": Trouble(refuse=lambda s, side, t: refusal(403, "insufficient buying power") if s == fund and t.date() == first_day else None), "days": 2},
        "one order taken, its answer lost": {"trouble": Trouble(lose_answer=lambda s, side, t: s == one and lost())},
        "one order never arrives": {"trouble": Trouble(refuse=lambda s, side, t: ConnectionError("simulated timeout") if s == one and late() else None)},
        "the broker cancels a fund's purchase once": {"trouble": Trouble(cancel=lambda s, side, t: s == fund and cancelled())},
        "broker away 09:32 to 09:50": {"trouble": Trouble(down=between(at(9, 32), at(9, 50))), "outage": 1200},
        "broker away all day": {"trouble": Trouble(down=between(at(9, 25), at(16))), "days": 2, "outage": 23400},
        "5% of reads fail": {"trouble": Trouble(fail=lambda call, t: ConnectionError("simulated") if call != "submit" and lucky.random() < 0.05 else None), "days": 2, "reads": False},
        "every call takes 3 seconds": {"trouble": Trouble(call_seconds=3)},
        "killed after an order was taken": {"trouble": Trouble(lose_answer=die(one)), "starts": 2},
        # nobody can say whether that order exists, so the daemon refuses to start until the answer is certain
        "killed before an order was sent": {"trouble": Trouble(refuse=die(one)), "starts": 6},
        "stopped at 09:33 and 13:00": {"events": [(at(9, 33), "stop"), (at(13), "stop")], "starts": 3},
        "starts at 15:57": {"begin": at(15, 57), "days": 2},
        "closes between the price and the order": {"begin": at(15, 58), "days": 2, "trouble": Trouble(
            after_quote=lambda s, t: max(0.0, (at(16) - t).total_seconds() + 1) if s == one and t.date() == first_day else 0.0)},
        "no day-start equity until 11:00": {"trouble": Trouble(no_day_start=lambda t: t < at(11))},
        "closes at 13:00": {"close": "13:00"},
        "the market stays shut": {"close": None, "days": 2},
    }


def hold_storms(day: Day, runtime: Path, env: dict[str, str], only: str | None = None, workers: int = 8) -> dict[str, list[str]]:
    names = [n for n in storms(day.first, ["?"], ["?"], set(), set()) if not only or only in n]
    return dict(_many(_hold, [(name, day, runtime, env) for name in names], workers))


_JOBS: tuple[Callable[[Any], tuple[str, list[str], str]], list[Any]]


def _nth(i: int) -> tuple[str, list[str], str]:
    return _JOBS[0](_JOBS[1][i])


def _many(work: Callable[[Any], tuple[str, list[str], str]], jobs: list[Any], workers: int) -> list[tuple[str, list[str]]]:
    """Each job in its own process, printed as it ends. Forked, not sent: a storm is made of functions."""
    import multiprocessing

    global _JOBS
    _JOBS = (work, jobs)
    out = []
    with contextlib.ExitStack() if workers < 2 else multiprocessing.get_context("fork").Pool(workers, maxtasksperchild=1) as pool:
        for name, found, line in map(work, jobs) if workers < 2 else pool.imap_unordered(_nth, range(len(jobs))):
            out.append((name, found))
            print(f"{'pass' if not found else 'FAIL'}  {name}: {line}" + "".join(f"\n      {p}" for p in found[:6]), flush=True)
    return sorted(out)


def _hold(job: tuple[str, Day, Path, dict[str, str]]) -> tuple[str, list[str], str]:
    name, day, runtime, env = job
    config = configure(runtime, env)
    open_ = day.first.replace(hour=9, minute=30, second=0, microsecond=0)
    funds = sorted(_targets_on(runtime, open_.date().isoformat()))
    bills, fixed = set(config.bill_symbols), set(config.hold_only_symbols)
    stocks = sorted(set(day.market.positions) - set(funds) - bills - fixed - {config.sleeve_symbol})
    how = storms(open_, stocks or funds, funds, bills, fixed)[name]
    share, slack = config.basket_pool / len(funds), 0.13 if how.get("loose") else 0.05
    sessions, today = dict(day.market.sessions), open_.date().isoformat()
    if "close" in how:
        if how["close"]:
            sessions[today] = ("09:30", how["close"])
        else:
            del sessions[today]
    m = day.market
    market = Market(m.cash, m.equity_yesterday, m.positions, m.last, sessions, m.bars, m.assets)
    coming = sorted(d for d in sessions if d >= today)
    final = _dt.date.fromisoformat(coming[how.get("days", 1) - 1 - (today not in sessions)])
    folder = workspace(runtime, history=False)
    try:
        r = run(name, folder, env, market, how.get("begin", open_ - _dt.timedelta(minutes=30)), _dt.datetime.combine(final, _dt.time(16, 5), NY),
                trouble=how.get("trouble"), events=how.get("events"))
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    found = problems(r, expect=dict.fromkeys(funds, (share * (1 - slack), share * (1 + slack))), starts=how.get("starts", 1),
                     outage=how.get("outage", 0.0), reads=how.get("reads", True))
    left = [s for s in stocks if s in r.broker.held]
    if left:
        found.append(f"{len(left)} stocks were not sold: {left[:5]}")
    return name, found, f"{len(r.broker.orders)} orders, {len(r.rounds)} rounds, least cash ${r.broker.least_cash:,.0f}"


def _targets_on(runtime: Path, day: str) -> list[str]:
    files = [json.loads(p.read_text(encoding="utf-8")) for p in (runtime / "basket").glob("targets-*.json")]
    current = max((f for f in files if f["effective"] <= day), key=lambda f: f["effective"])
    return list(current["symbols"])


# --- the full history on a slow machine -----------------------------------------------------------


def under_load(day: Day, runtime: Path, env: dict[str, str], speeds: tuple[float, ...] = (1, 5, 10)) -> dict[str, list[str]]:
    """The recorded day with the whole journal, each second of work counted `slow` times; then the readers beside it."""
    return dict(_many(_one_load, [(slow, slow == speeds[0], speeds[-1], day, runtime, env) for slow in speeds], len(speeds)))


def _one_load(job: tuple[float, bool, float, Day, Path, dict[str, str]]) -> tuple[str, list[str], str]:
    slow, with_readers, slowest, day, runtime, env = job
    folder, note = workspace(runtime, history=True), ""
    try:
        began = _time.process_time()
        r = run(f"{slow:g} times slower", folder, env, day.market, day.first - _dt.timedelta(minutes=30),
                day.first.replace(hour=16, minute=5), slow=slow)
        worked = _time.process_time() - began
        found = problems(r)
        if with_readers:
            more, note = _readers(folder, env, slowest)
            found += more
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return r.name, found, (f"{len(r.rounds)} rounds, longest gap {r.round_gap() / 60:.1f} min, longest silence {r.silence() / 60:.1f} min, "
                           f"{worked:.0f} s of work{note}")


def _readers(folder: Path, env: dict[str, str], slow_limit: float) -> tuple[list[str], str]:
    """How long `doctor` takes on this journal, and how long any reader keeps the daemon from writing."""
    from autopoiesis import atomicio, doctor
    from autopoiesis import journal as journals

    held: list[float] = []
    real = atomicio.file_lock

    @contextlib.contextmanager
    def timed(*args: Any, **kwargs: Any):
        with real(*args, **kwargs):
            began = _time.process_time()
            try:
                yield
            finally:
                held.append(_time.process_time() - began)

    out = []
    journals.file_lock = timed
    try:
        began = _time.process_time()
        doctor.run_doctor(configure(folder, env), skip_broker=True)
        took = _time.process_time() - began
        journals.JsonlJournal(folder / "journal.jsonl").read_events()
    finally:
        journals.file_lock = real
    if took > DOCTOR_LIMIT:
        out.append(f"doctor needs {took:.0f} s and is stopped after {DOCTOR_LIMIT}")
    if max(held or [0.0]) * slow_limit > LOCK_LIMIT:
        out.append(f"a reader holds the journal's lock for {max(held):.1f} s; on a machine {slow_limit:g} times slower the daemon loses a record")
    return out, f"; doctor worked for {took:.0f} s, the journal's lock was held for at most {max(held or [0.0]):.1f} s"


# --- outside data, one calculation, installing ----------------------------------------------------


class _HTTPError(OSError):
    """SIMULATED: the status is where yfinance's client puts it, in `response`, and `code` is 0."""

    def __init__(self, status: int):
        super().__init__(f"HTTP Error {status}")
        self.code, self.response = 0, types.SimpleNamespace(status_code=status)


OUTSIDE_FAULTS: dict[str, Any] = {"timeout": TimeoutError("simulated timeout"), "404": _HTTPError(404), "429": _HTTPError(429),
                                  "500": _HTTPError(500), "empty": {}, "not JSON": ValueError("simulated: a web page instead of JSON")}


def outside_data() -> dict[str, list[str]]:
    """Each outside reader with each fault: it must not raise, must not call it "ok", and must keep what other requests gave."""
    import refresh_information as info

    def answer(fault: Any) -> Any:
        if isinstance(fault, BaseException):
            raise fault
        return fault

    def yahoo(about: Any, calendar: Any) -> tuple[dict, dict]:
        class Ticker:
            def __init__(self, _symbol: str):
                pass

        Ticker.info = property(lambda _s: answer(about))  # type: ignore[attr-defined]
        Ticker.calendar = property(lambda _s: answer(calendar))  # type: ignore[attr-defined]
        before = sys.modules.get("yfinance")
        sys.modules["yfinance"] = types.SimpleNamespace(Ticker=Ticker)  # type: ignore[assignment]
        try:
            return info.fetch_yahoo("FUND")
        finally:
            if before is None:
                del sys.modules["yfinance"]
            else:
                sys.modules["yfinance"] = before

    good = {"trailingPE": 15.0, "priceToBook": 1.2}
    out: dict[str, list[str]] = {}
    for name, fault in OUTSIDE_FAULTS.items():
        for reader, call in (("company data", lambda f=fault: yahoo(f, f)), ("earnings date", lambda f=fault: yahoo(good, f)),
                             ("dividends", lambda f=fault: info.fetch_dividends("FUND", lambda _s: answer(f))),
                             ("option prices", lambda f=fault: info.fetch_options_iv("FUND", lambda _p, _q: answer(f)))):
            key = f"{reader}: {name}"
            try:
                fields, status = call()
            except Exception as exc:
                out[key] = [f"raised {type(exc).__name__}, so every later symbol is lost too"]
                continue
            found = []
            failed = name not in ("404", "empty")
            partial = reader == "earnings date"
            if status["status"] == "ok" and (failed or not partial):
                found.append("reported as ok")
            if failed and status["status"] != "error":
                found.append(f"a failing source is reported as {status['status']}")
            if partial and name in ("404", "empty") and "valuation" not in fields:
                found.append("a fund without an earnings date loses its valuation")
            out[key] = found
    return out


def one_calculation(weeks: int = 12) -> dict[str, list[str]]:
    """The weekly live selection against the research selection on the same SYNTHETIC prices, week after week."""
    import basket_targets as live
    from autopoiesis.replay import ReplayBar
    from autopoiesis.research import xsection
    from autopoiesis.research.gate_calibration import universe_panel
    from autopoiesis.research.universe import members_at

    draw, start = random.Random(20261228), _dt.date(2024, 1, 1)
    first = 560  # the 252 sessions a score reads all have full membership by then
    days = first + 5 * weeks
    market = [draw.gauss(0.0004, 0.012) for _ in range(days)]
    bars: dict[str, list[Any]] = {}
    for k in range(60):
        close, beta, drift, rows = 40.0 + k, 0.4 + 0.025 * k, draw.gauss(0, 0.0006), []
        for i in range(days):
            close *= 1 + beta * market[i] + drift + draw.gauss(0, 0.015)
            stamp = _dt.datetime.combine(start + _dt.timedelta(days=i), _dt.time(), tzinfo=UTC)
            rows.append(ReplayBar(timestamp=stamp, open=close, high=close, low=close, close=close, volume=1e6))
        bars[f"S{k:02d}"] = rows
    names, dates = sorted(bars), [start + _dt.timedelta(days=i) for i in range(days)]
    panel = universe_panel(bars, {d: m for d in dates[::5] if (m := members_at(d, bars, top_n=500))}, cutoff=dates[-1] + _dt.timedelta(days=1))
    out = {}
    for label, strategy, score, keep, buffer in (("v6", live.STRATEGY_ID, "MOM_12_1", xsection.V6_KEEP, 1.0),
                                                 ("v7", live.V7_BASKET_STRATEGY_ID, "MOM_IDIOMOM_IDIOREV1_5", xsection.V7_KEEP, xsection.V7_BUFFER)):
        research = xsection.selector(score, panel, keep=keep, buffer_mult=buffer)
        held: list[str] = []
        found = []
        for t in range(first, days, 5):
            _, held = live.select_targets(bars, dates[t], strategy_id=strategy, prev_held=held)
            wanted = research(t, names)
            if sorted(held) != sorted(wanted):
                found.append(f"{dates[t]}: {len(set(wanted) - set(held))} of {len(wanted)} research holdings are not in the live list")
        out[f"{label}: live and research hold the same"] = found
    return out


_SYSTEMCTL = r"""#!/usr/bin/env python3
# SIMULATED systemctl for the rehearsal: answers from the units in its own folder and changes nothing.
import pathlib, sys
units = pathlib.Path(__file__).resolve().parents[1] / "config" / "systemd" / "user"
if "show-environment" in sys.argv:
    print("XDG_CONFIG_HOME=" + str(units.parents[1]))
elif "show" in sys.argv and "autopoiesis.service" in sys.argv:
    print("ActiveState=active")
    print("MainPID=1")
    for line in (units / "autopoiesis.service").read_text().splitlines():
        if line.startswith("WorkingDirectory="):
            print(line)
"""


def installing(tree: Path = ROOT) -> dict[str, list[str]]:
    """Deploy twice and go back once with the real tools, in a temporary folder with a stand-in for systemd."""
    import re
    import subprocess

    base = Path(tempfile.mkdtemp(prefix="rehearsal-install-"))
    main_, units, tools = base / "main", base / "config" / "systemd" / "user", base / "bin"
    keep = {k: v for k, v in os.environ.items() if k in ("LANG", "LC_ALL", "LD_LIBRARY_PATH", "TMPDIR")}
    env = {**keep, "HOME": str(base), "XDG_CONFIG_HOME": str(base / "config"), "XDG_RUNTIME_DIR": str(base / "run"),
           "PATH": f"{tools}:{Path(sys.executable).parent}:/usr/bin:/bin", "AUTOPOIESIS_ENVBIN": str(Path(sys.executable).parent),
           "AUTOPOIESIS_MARKET_OPEN": "0", "GIT_CONFIG_GLOBAL": "/dev/null", "OPENBLAS_NUM_THREADS": "1"}
    out: dict[str, list[str]] = {}

    def do(*cmd: str, cwd: Path = main_) -> subprocess.CompletedProcess:
        return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=600)

    def must(*cmd: str, cwd: Path = main_) -> str:
        done = do(*cmd, cwd=cwd)
        if done.returncode:
            raise RuntimeError(f"{cmd[:3]} failed: {(done.stderr or done.stdout)[-300:]}")
        return done.stdout.strip()

    def commit(text: str) -> str:
        with (main_ / "src" / "autopoiesis" / "__init__.py").open("a", encoding="utf-8") as f:
            f.write(f"\n# {text}\n")
        must("git", "add", "-A")
        must("git", "-c", "user.name=rehearsal", "-c", "user.email=rehearsal@example.invalid", "commit", "-q", "-m", text)
        return must("git", "rev-parse", "HEAD")

    def rehearsed() -> None:
        ledger = main_ / "docs" / "evidence" / "rehearsals.jsonl"
        ledger.parent.mkdir(parents=True, exist_ok=True)
        with ledger.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"code": code_digest(main_), "failed": []}) + "\n")

    def state(sha: str) -> list[str]:
        """What is wrong with the installed units if release `sha` is meant to run."""
        release, found = main_ / "releases" / sha[:12], []
        texts = {u.name: u.read_text(encoding="utf-8") for u in units.iterdir() if u.suffix in (".service", ".timer")}
        if f"WorkingDirectory={release}" not in texts.get("autopoiesis.service", ""):
            found.append("the daemon's unit does not run from this release")
        for name, text in sorted(texts.items()):
            if set(re.findall(r"releases/([0-9a-f]+)", text)) - {sha[:12]}:
                found.append(f"{name} runs from another release")
            if "@" in re.sub(r"\S+@\S+\.\S+", "", text).replace("%", ""):
                found.append(f"{name} has a placeholder left in it")
        print_ = must(sys.executable, "-c", "import sys; sys.path.insert(0, 'src'); from autopoiesis.daemon import source_fingerprint as f; print(f())", cwd=release)
        for name in ("market-preflight.service", "market-open-verify.service"):
            if print_ not in texts.get(name, ""):
                found.append(f"{name} expects another build")
        if (release / "runtime").resolve() != (main_ / "runtime").resolve():
            found.append("the release does not use the shared runtime folder")
        return found

    try:
        for folder in (units, tools, base / "run", base / "models", base / "config" / "autopoiesis"):
            folder.mkdir(parents=True)
        (tools / "systemctl").write_text(_SYSTEMCTL, encoding="utf-8")
        for name in ("systemd-analyze", "ollama"):
            (tools / name).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        for tool in tools.iterdir():
            tool.chmod(0o755)
        (base / "config" / "autopoiesis" / "env").write_text(f"OLLAMA_BIN={tools}/ollama\nOLLAMA_MODELS={base}/models\n", encoding="utf-8")
        files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=tree, capture_output=True, text=True, check=True).stdout.split("\n")
        for name in filter(None, files):
            if (tree / name).is_file() and not name.startswith(("docs/evidence/", "runtime", "releases")):
                (main_ / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(tree / name, main_ / name)
        (main_ / "runtime").mkdir()
        must("git", "init", "-q", "-b", "main")
        first = commit("first build")
        must("git", "worktree", "add", "-q", "--detach", f"releases/{first[:12]}", first)
        (units / "autopoiesis.service").write_text(f"[Service]\nWorkingDirectory={main_}/releases/{first[:12]}\n", encoding="utf-8")
        (units / "market-preflight.service").write_text(f"[Service]\nWorkingDirectory={main_}/releases/{first[:12]}\n", encoding="utf-8")
        deploy = (sys.executable, "tools/deploy_release.py", "--approved-by", "rehearsal", "--install-service")
        second, third = commit("second build"), ""
        for step in ("a new build", "the build after it"):
            third = third or ""
            if step == "the build after it":
                third = commit("third build")
            if step == "a new build":
                out["installing what was never rehearsed is refused"] = [] if do(*deploy).returncode else ["it was installed"]
            rehearsed()
            done = do(*deploy)
            out[f"install {step}"] = state(third or second) if done.returncode == 0 else [f"refused: {(done.stderr or done.stdout)[-300:]}"]
        done = do(*deploy, "--rollback", second)
        out["go back to the build before"] = state(second) if done.returncode == 0 else [f"refused: {(done.stderr or done.stdout)[-300:]}"]
        env["AUTOPOIESIS_MARKET_OPEN"] = "1"
        commit("fourth build")
        rehearsed()
        out["installing while the market is open is refused"] = [] if do(*deploy).returncode else ["it was installed"]
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        out["install"] = [str(exc)[:400]]
    finally:
        shutil.rmtree(base, ignore_errors=True)
    return out


def show(found: dict[str, list[str]]) -> None:
    for name, wrong in found.items():
        print(f"{'pass' if not wrong else 'FAIL'}  {name}" + "".join(f"\n      {p}" for p in wrong[:4]), flush=True)


def pretend(folder: Path) -> tuple[Day, dict[str, str]]:
    """A SYNTHETIC account, market and settings, so that the storms also run where there is no runtime folder."""
    from autopoiesis.basket import INDEX_FUNDS, INDEX_STRATEGY_ID, V7_BASKET_STRATEGY_ID, body_sha256

    draw, first = random.Random(7), _dt.datetime(2026, 12, 28, 9, 30, tzinfo=NY)
    names = [*INDEX_FUNDS, "SPY", "TLT", "BIL", "SGOV", "OLDA", "OLDB", "OLDC"]
    last = dict(zip(names, (330.0, 150.0, 680.0, 90.0, 91.5, 100.5, 50.0, 200.0, 20.0), strict=True))
    weekdays = [d for i in range(-1100, 20) if (d := first.date() + _dt.timedelta(days=i)).weekday() < 5]
    bars: dict[str, list[list[Any]]] = {}
    for s in names:
        close, rows = last[s], []
        for d in reversed([d for d in weekdays if d < first.date()]):
            rows.append([f"{d}T05:00:00+00:00", close, close * 1.004, close * 0.996, close, 1e6])
            close /= 1 + draw.gauss(0.0003, 0.0002 if s in ("BIL", "SGOV") else 0.008)
        bars[s] = rows[::-1]
    held = {"SPY": 10.0, "TLT": 20.0, "BIL": 200.0, "OLDA": 200.0, "OLDB": 50.0, "OLDC": 500.0}
    asset = {"class": "us_equity", "exchange": "ARCA", "status": "active", "tradable": True, "marginable": True, "shortable": True,
             "easy_to_borrow": True, "fractionable": True}
    cash = 30_000.0
    market = Market(cash, cash + sum(q * last[s] for s, q in held.items()), held, last,
                    {d.isoformat(): ("09:30", "16:00") for d in weekdays[-30:]}, bars, {s: {**asset, "symbol": s, "name": s} for s in names})
    (folder / "basket").mkdir(parents=True, exist_ok=True)
    for as_of, effective, strategy, symbols in (("2026-12-18", "2026-12-21", V7_BASKET_STRATEGY_ID, ["OLDA", "OLDB", "OLDC"]),
                                                ("2026-12-24", "2026-12-28", INDEX_STRATEGY_ID, list(INDEX_FUNDS))):
        body: dict[str, Any] = {"as_of": as_of, "commit": "synthetic", "created_at": f"{as_of}T18:00:00-05:00", "effective": effective,
                                "members": len(symbols), "strategy_id": strategy, "symbols": symbols, "spec_sha256": "synthetic",
                                "universe": {"dir": "synthetic", "end": as_of, "set_sha256": "synthetic"}}
        body["sha256"] = body_sha256(body)
        (folder / "basket" / f"targets-{effective}.json").write_text(json.dumps(body), encoding="utf-8")
    env = {"AUTOPOIESIS_MODE": "paper", "AUTOPOIESIS_MANAGE_ACCOUNT": "true", "AUTOPOIESIS_SYMBOLS": "SPY,BIL,TLT", "AUTOPOIESIS_ALLOWLIST": "SPY,BIL,TLT",
           "AUTOPOIESIS_MAX_POSITION_VALUE": "25000", "AUTOPOIESIS_MAX_TOTAL_EXPOSURE": "105000", "AUTOPOIESIS_MAX_NON_BILL_EXPOSURE": "71000",
           "AUTOPOIESIS_UNIVERSE": "tradable", "AUTOPOIESIS_ATTENTION_SLOTS": "0", "AUTOPOIESIS_LLM_ADJUDICATION": "off",
           "AUTOPOIESIS_MAX_TRADES_PER_DAY": "100", "AUTOPOIESIS_MAX_DAILY_CYCLES": "1200", "AUTOPOIESIS_SLEEVE_SYMBOL": "SPY",
           "AUTOPOIESIS_SLEEVE_POOL": "20000", "AUTOPOIESIS_SLEEVE_TARGET_VOL": "10", "AUTOPOIESIS_HOLD_ONLY_SYMBOLS": "TLT",
           "AUTOPOIESIS_BASKET_POOL": "30000", "AUTOPOIESIS_BASKET_STRATEGY": INDEX_STRATEGY_ID, "AUTOPOIESIS_CURRICULUM_ENABLED": "false",
           "AUTOPOIESIS_BILL_SYMBOLS": "BIL,SGOV", "AUTOPOIESIS_BILL_RESERVE": "5000"}
    return Day(market, [], first, first.replace(hour=16), 0, cash, held), env


# --- the record a deploy asks for -----------------------------------------------------------------


def code_digest(tree: Path) -> str:
    """Identifies the code that trades and installs: every source file, tool, the entry script and the Makefile."""
    import hashlib

    files = [p for folder in ("src", "tools") for p in (tree / folder).rglob("*") if p.is_file() and "__pycache__" not in p.parts and ".egg-info" not in str(p)]
    digest = hashlib.sha256()
    for path in sorted([*files, *(tree / n for n in ("autopoiesis", "Makefile", "pyproject.toml") if (tree / n).is_file())]):
        digest.update(f"{path.relative_to(tree)}\0".encode() + path.read_bytes() + b"\0")
    return digest.hexdigest()[:16]


def missing_rehearsal(tree: Path) -> str | None:
    """Why this code may not be deployed yet, or None if its last full rehearsal passed."""
    ledger, code = tree / "docs" / "evidence" / "rehearsals.jsonl", code_digest(tree)
    rows = [json.loads(x) for x in ledger.read_text(encoding="utf-8").splitlines() if x.strip()] if ledger.exists() else []
    mine = [r for r in rows if r["code"] == code]
    if not mine:
        return f"this code ({code}) was never rehearsed; run `make rehearse`"
    if mine[-1]["failed"]:
        return f"the last rehearsal of this code failed: {', '.join(mine[-1]['failed'][:3])}"
    return None


# --- command line ---------------------------------------------------------------------------------


def capture(path: Path) -> None:
    """Read what the simulated broker must know about the market. Sends no order; keeps no account number."""
    from autopoiesis.broker_client import make_client
    from autopoiesis.config import AgentConfig

    config = AgentConfig.from_env()
    client = make_client(config)
    today = _dt.date.today()
    raw = lambda x: x._raw  # noqa: E731
    held = {raw(p)["symbol"] for p in client.list_positions()}
    symbols = sorted(held | set(config.symbols) | set(config.allowlist) | set(config.bill_symbols) | _targets(config.basket_targets_dir.parent)
                     | {"SPY", "QQQ", "TLT", "GLD"})
    keep = ("symbol", "class", "exchange", "status", "tradable", "name", "marginable", "shortable", "easy_to_borrow", "fractionable")
    bars = {}
    for s in symbols:
        frame = client.get_bars(s, "1Day", (today - _dt.timedelta(days=1100)).isoformat(), (today - _dt.timedelta(days=1)).isoformat(), adjustment="all").df
        bars[s] = [[i.isoformat(), *(float(row[k]) for k in ("open", "high", "low", "close", "volume"))] for i, row in frame.iterrows()]
        _time.sleep(0.4)
    facts = {
        "captured": today.isoformat(),
        "calendar": [{k: str(v) for k, v in raw(d).items()} for d in client.get_calendar(start=(today - _dt.timedelta(days=30)).isoformat(),
                                                                                          end=(today + _dt.timedelta(days=30)).isoformat())],
        "assets": [{k: raw(a).get(k) for k in keep} for a in client.list_assets(status="active", asset_class="us_equity")],
        "trade": {s: rows[-1][4] for s, rows in bars.items() if rows}, "bars": bars,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(facts), encoding="utf-8")
    path.chmod(0o600)
    print(f"{len(facts['assets'])} assets, bars of {len(bars)} symbols, {len(facts['calendar'])} sessions")


def last_day(runtime: Path) -> str:
    """The newest session the journal holds to its end."""
    found = set()
    with (runtime / "journal.jsonl").open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if '"snapshot"' in line:
                with contextlib.suppress(ValueError, KeyError):
                    t = _ny(json.loads(line)["snapshot"]["timestamp"])
                    if t.time() >= _dt.time(15, 45):
                        found.add(t.date().isoformat())
    if not found:
        raise SystemExit("the journal holds no complete session")
    return max(found)


def replay(day: Day, runtime: Path, env: dict[str, str]) -> dict[str, list[str]]:
    folder, name = workspace(runtime, history=False), f"{day.first:%Y-%m-%d} again"
    try:
        r = run(name, folder, env, day.market, day.first - _dt.timedelta(seconds=5), day.first.replace(hour=16, minute=5))
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    wrong, notes = compare(day, r)
    found = {name: problems(r) + wrong}
    show(found)
    print(f"      {len(day.orders)} real orders, {len(r.broker.orders)} rehearsed; cash at the close ${day.end_cash:,.0f} and ${r.broker.cash:,.0f}"
          + "".join(f"\n      note: {n}" for n in notes[:6]), flush=True)
    return found


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("what", choices=["all", "short", "parts", "storms", "day", "load", "capture"])
    p.add_argument("--runtime", type=Path, default=ROOT / "runtime" / "autopoiesis", help="read only")
    p.add_argument("--market", type=Path, default=None)
    p.add_argument("--settings", type=Path, default=None, help="the deployment's settings file; nothing secret is taken from it")
    p.add_argument("--date", default=None, help="the session to replay; the newest complete one if left out")
    p.add_argument("--start", default="2026-12-28", help="the session whose opening account the storms and the load begin with")
    p.add_argument("--only", default=None, help="storms whose name contains this")
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--slow", type=float, nargs="+", default=[1, 5, 10])
    args = p.parse_args(argv)
    path = args.market or args.runtime / "rehearsal" / "market.json"
    if args.what == "capture":
        capture(path)
        return 0
    code, found = code_digest(ROOT), {}
    if args.what in ("all", "short", "parts"):
        found.update({**outside_data(), **one_calculation(), **installing()})
        show(found)
    if args.what == "short":
        folder = Path(tempfile.mkdtemp(prefix="rehearsal-synthetic-"))
        try:
            day, env = pretend(folder)
            print("SYNTHETIC account and market, SIMULATED broker and clock.")
            with simulated():
                found.update(hold_storms(day, folder, env, args.only, args.workers))
        finally:
            shutil.rmtree(folder, ignore_errors=True)
    elif args.what != "parts":
        facts, env = json.loads(path.read_text(encoding="utf-8")), settings(args.settings)
        newest = args.date or last_day(args.runtime)
        if args.what in ("all", "day"):
            print(f"SIMULATED broker and clock. The real session of {newest} again.")
            with simulated():
                found.update(replay(recorded_day(args.runtime, newest, facts), args.runtime, env))
        if args.what != "day":
            day = recorded_day(args.runtime, args.start, facts)
            print(f"SIMULATED broker and clock. Start: the account of {args.start}, {len(day.market.positions)} positions.")
            with simulated():
                if args.what in ("all", "storms"):
                    found.update(hold_storms(day, args.runtime, env, args.only, args.workers))
                if args.what in ("all", "load"):
                    found.update(under_load(day, args.runtime, env, tuple(args.slow)))
    failed = sorted(name for name, wrong in found.items() if wrong)
    print(f"{len(found) - len(failed)} of {len(found)} pass")
    if args.what == "all" and not args.only:
        if code_digest(ROOT) != code:
            print("the code changed while it was rehearsed: nothing recorded")
            return 1
        ledger = ROOT / "docs" / "evidence" / "rehearsals.jsonl"
        with ledger.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": _dt.datetime.now(UTC).isoformat(timespec="seconds"), "code": code, "scenarios": len(found), "failed": failed,
                                "day": newest}, sort_keys=True) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
