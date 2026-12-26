import os
import random
import signal
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from synthetic_evidence import synthetic_spec

from autopoiesis.config import AgentConfig
from autopoiesis.curriculum import StructuredCurriculumAgent
from autopoiesis.daemon import AgentDaemon, DaemonAlreadyRunningError
from autopoiesis.guardian import Guardian
from autopoiesis.health import HealthMonitor
from autopoiesis.journal import JsonlJournal
from autopoiesis.knowledge_admission import KnowledgeAdmission
from autopoiesis.knowledge_library import KnowledgeLibrary
from autopoiesis.learning_evidence import capture
from autopoiesis.models import (
    AccountSnapshot,
    BrokerEvidenceBatch,
    CurriculumTask,
    CycleRecord,
    DataSnapshot,
    ExecutionResult,
    GuardianResult,
    PortfolioHistoryPoint,
    PositionSnapshot,
    StrategySpec,
    TradeDecision,
)
from autopoiesis.order_reconciler import ReconciliationReport
from autopoiesis.reflection_memory import ReflectionMemory
from autopoiesis.strategy_admission import StrategyAdmission
from autopoiesis.strategy_engine import StrategyLibrary, StrategyLifecycleManager


def config(tmp_path, *, symbols=("SPY",), interval=1):
    return AgentConfig(
        mode="paper",
        symbols=symbols,
        allowlist=frozenset(symbols),
        alpaca_api_key="key",
        alpaca_secret_key="secret",
        alpaca_base_url="https://paper-api.alpaca.markets",
        ollama_base_url="http://localhost:11434",
        model="deepseek-r1:8b",
        gpu_devices="0",
        journal_path=tmp_path / "journal.jsonl",
        max_position_value=1000,
        max_daily_loss=500,
        daemon_interval_seconds=interval,
        max_trades_per_day=10,
        max_daily_cycles=100,
        heartbeat_path=tmp_path / "heartbeat.json",
        pidfile_path=tmp_path / "daemon.pid",
        strategy_dir=tmp_path / "strategies",
        # Isolated deliberately. `knowledge_dir` defaults to the production
        # runtime path, so any daemon test that proposes or admits an artifact was
        # writing into the live knowledge library - which is how a test can pass,
        # fail, or mutate real state depending on what the agent had already
        # learned. The knowledge tests below assert on emptiness, so a shared
        # directory makes them assert on the agent's history instead.
        knowledge_dir=tmp_path / "knowledge",
        reflection_window=10,
        curriculum_enabled=False,
    )


class FakeLoop:
    def __init__(self, journal=None, strategy_id=None, action="HOLD", quantity=0, status="SKIPPED", confidence=0.1, strategy_spec=None):
        self.symbols = []
        self.journal = journal
        self.strategy_id = strategy_id
        self.action = action
        self.quantity = quantity
        self.status = status
        self.confidence = confidence
        # Synthetic selected behavior is explicitly part of this fixture.
        self.strategy_spec = strategy_spec or (synthetic_spec(strategy_id) if strategy_id else None)

    def run_once(self, symbol):
        self.symbols.append(symbol)
        snapshot = DataSnapshot(
            symbol=symbol,
            timestamp=datetime.now(tz=timezone.utc),
            market_open=True,
            last_price=100,
            source="alpaca",
            account=AccountSnapshot(
                equity=100_000, cash=100_000, buying_power=100_000, portfolio_value=100_000, daily_loss=0
            ),
        )
        record = CycleRecord(
            cycle_id=f"cycle-{len(self.symbols)}",
            snapshot=snapshot,
            decision=TradeDecision(symbol=symbol, action=self.action, quantity=self.quantity, confidence=self.confidence, rationale="test", strategy_id=self.strategy_id, strategy_provenance=capture(self.strategy_spec) if self.strategy_spec else None),
            guardian=GuardianResult(approved=True, reason="approved"),
            execution=ExecutionResult(status=self.status, order_id=None, filled_quantity=0, message="test"),
            strategy_id=self.strategy_id,
        )
        if self.journal is not None:
            self.journal.append(record)
        return record


class FailingLoop:
    def run_once(self, symbol):
        raise RuntimeError("boom")


class FailingReflectionMemory(ReflectionMemory):
    def reflect(self, records, evidence=None, fills=None, seeded_fills=None,
                cumulative_cycles=None, cumulative_trade_attempts=None, full_records=None):
        raise RuntimeError("reflection boom")


class FailingCurriculum:
    def propose(self, **kwargs):
        raise RuntimeError("curriculum boom")


class CapturingCurriculum:
    def __init__(self):
        self.kwargs = None

    def propose(self, **kwargs):
        self.kwargs = kwargs
        return StructuredCurriculumAgent().propose(**kwargs)


class FakeScheduler:
    def __init__(self, open_: bool):
        self.open = open_

    def should_trade_now(self):
        return self.open


class FakeEvidenceProvider:
    def __init__(self):
        self.calls = 0

    def ingest(self, *, window_start, window_end):
        self.calls += 1
        return BrokerEvidenceBatch(
            generated_at=window_end,
            window_start=window_start,
            window_end=window_end,
            portfolio_history=(
                PortfolioHistoryPoint(
                    timestamp=window_end,
                    equity=100_500,
                    profit_loss=500,
                    profit_loss_pct=0.005,
                ),
            ),
        )


class FakeReconciler:
    def __init__(self, matched: bool):
        self.matched = matched
        self.calls = 0

    def reconcile(self):
        self.calls += 1
        return ReconciliationReport(
            matched=self.matched,
            submitted_order_ids=(),
            broker_open_order_ids=("broker-extra",) if not self.matched else (),
            extra_broker_orders=("broker-extra",) if not self.matched else (),
            message="matched" if self.matched else "broker has open orders not found in journal",
        )


def test_signal_stop_boundary_performs_no_io(tmp_path, monkeypatch):
    daemon = AgentDaemon(config=config(tmp_path), loop=FakeLoop())
    calls = []
    monkeypatch.setattr(daemon, "_heartbeat", lambda *args: calls.append(args))
    daemon._request_stop(signal.SIGTERM, None)
    assert daemon._stop_requested
    assert calls == []


@pytest.mark.parametrize("oversleep", [0.0, 0.25])
def test_default_wait_preserves_duration_with_bounded_sleeps(tmp_path, monkeypatch, oversleep):
    """Synthetic clock advances prove polling respects the original monotonic deadline."""
    daemon = AgentDaemon(config=config(tmp_path), loop=FakeLoop())
    elapsed = 0.0
    sleeps = []

    def sleep(seconds):
        nonlocal elapsed
        sleeps.append(seconds)
        elapsed += seconds + oversleep

    monkeypatch.setattr("autopoiesis.daemon.time.monotonic", lambda: elapsed)
    monkeypatch.setattr("autopoiesis.daemon.time.sleep", sleep)
    daemon.sleep(2.5)
    assert elapsed == pytest.approx(2.5)
    assert all(0 < seconds <= 1.0 for seconds in sleeps)
    assert sleeps == ([1.0, 1.0, 0.5] if not oversleep else [1.0, 1.0])


def test_default_wait_does_not_return_before_requested_duration(tmp_path):
    daemon = AgentDaemon(config=config(tmp_path), loop=FakeLoop())
    started = time.monotonic()
    daemon.sleep(0.03)
    assert time.monotonic() - started >= 0.03


def test_explicit_sleep_callback_keeps_its_contract_even_after_stop(tmp_path):
    class Sleep:
        def __init__(self):
            self.calls = []

        def __bool__(self):
            return False

        def __call__(self, seconds):
            self.calls.append(seconds)

    callback = Sleep()
    daemon = AgentDaemon(config=config(tmp_path), loop=FakeLoop(), sleep=callback)
    daemon.stop()
    assert daemon.sleep is callback
    daemon.sleep(30)
    assert callback.calls == [30]


def test_stop_boundary_after_maintenance_skips_clock_and_sleep(tmp_path, monkeypatch):
    calls = []

    class Scheduler:
        def should_trade_now(self):
            calls.append("clock")
            return False

    daemon = AgentDaemon(config=config(tmp_path), loop=FakeLoop(), scheduler=Scheduler(),
                         sleep=lambda seconds: calls.append("sleep"))
    monkeypatch.setattr(daemon, "_maintenance", daemon.stop)
    assert daemon.run() == 0
    assert calls == []


def test_stop_boundary_between_maintenance_stages_skips_later_work(tmp_path, monkeypatch):
    daemon = AgentDaemon(config=config(tmp_path), loop=FakeLoop())
    calls = []

    def stop_first_stage():
        calls.append("unresolved")
        daemon.stop()

    monkeypatch.setattr(daemon, "_resolve_unresolved_submissions", stop_first_stage)
    monkeypatch.setattr(daemon, "_resolve_pending_fills", lambda: calls.append("fills"))
    monkeypatch.setattr(daemon, "_latest_evidence_batch", lambda: calls.append("evidence"))
    monkeypatch.setattr(daemon, "_ingest_broker_evidence", lambda: calls.append("ingest"))
    monkeypatch.setattr(daemon, "_manage_strategy_lifecycle", lambda **kwargs: calls.append("lifecycle"))
    daemon._maintenance()
    assert calls == ["unresolved"]


def test_stop_boundary_after_run_once_skips_post_cycle_work(tmp_path, monkeypatch):
    loop = FakeLoop()
    daemon = AgentDaemon(config=config(tmp_path), loop=loop)
    run_once = loop.run_once
    calls = []

    def stop_and_return_record(symbol):
        daemon.stop()
        return run_once(symbol)

    monkeypatch.setattr(loop, "run_once", stop_and_return_record)
    monkeypatch.setattr(daemon, "_post_cycle", lambda: calls.append("post-cycle"))
    daemon._run_symbol("SPY")
    assert daemon.cycle_count == daemon.daily_cycle_count == 1
    assert calls == []


def test_clock_failure_stop_boundary_skips_backoff_sleep(tmp_path):
    calls = []

    class Scheduler:
        def should_trade_now(self):
            daemon.stop()
            raise RuntimeError("synthetic clock failure")

    daemon = AgentDaemon(config=config(tmp_path), loop=FakeLoop(), scheduler=Scheduler(),
                         sleep=lambda seconds: calls.append(seconds))
    assert not daemon._should_trade_now()
    assert calls == []


def test_completed_cycle_is_counted_exactly_once_when_callback_raises(tmp_path):
    def failed_callback(count):
        raise RuntimeError("synthetic callback failure")

    daemon = AgentDaemon(config=config(tmp_path), loop=FakeLoop(), on_cycle_count=failed_callback)
    daemon.last_cycle_id = "previous-cycle"
    daemon._run_symbol("SPY")
    assert daemon.cycle_count == daemon.daily_cycle_count == 1
    assert daemon.error_count == 1
    assert daemon.last_cycle_id == "cycle-1"


def test_completed_cycle_is_counted_exactly_once_when_post_cycle_raises(tmp_path, monkeypatch):
    daemon = AgentDaemon(config=config(tmp_path), loop=FakeLoop())

    def failed_post_cycle():
        raise RuntimeError("synthetic post-cycle failure")

    monkeypatch.setattr(daemon, "_post_cycle", failed_post_cycle)
    daemon._run_symbol("SPY")
    assert daemon.cycle_count == daemon.daily_cycle_count == 1
    assert daemon.error_count == 1


def test_stop_boundary_between_strategy_screens_skips_later_candidates(tmp_path, monkeypatch):
    cfg = config(tmp_path)
    library = StrategyLibrary(cfg.strategy_dir)
    library.save(synthetic_spec("first"))
    library.save(synthetic_spec("second"))
    daemon = AgentDaemon(config=cfg, loop=FakeLoop(), strategy_library=library,
                         journal=JsonlJournal(cfg.journal_path))
    calls = []

    def stop_first_screen(strategy_id, **kwargs):
        calls.append(strategy_id)
        daemon.stop()

    monkeypatch.setattr(daemon, "_screen_candidate", stop_first_screen)
    daemon._screen_all_strategies()
    assert calls == ["first"]


def test_stop_boundary_during_post_cycle_reflection_skips_lifecycle_and_curriculum(tmp_path, monkeypatch):
    cfg = config(tmp_path)
    daemon = AgentDaemon(config=cfg, loop=FakeLoop(), journal=JsonlJournal(cfg.journal_path),
                         reflection_memory=ReflectionMemory(tmp_path / "reflection.json"),
                         curriculum_agent=CapturingCurriculum(), reflect_every=1)
    daemon.cycle_count = 1
    calls = []

    def stop_during_reflection(**kwargs):
        calls.append("reflection")
        daemon.stop()

    monkeypatch.setattr(daemon, "_reflect", stop_during_reflection)
    monkeypatch.setattr(daemon, "_manage_strategy_lifecycle", lambda **kwargs: calls.append("lifecycle"))
    monkeypatch.setattr(daemon, "_curriculum_proposal", lambda: calls.append("curriculum"))
    daemon._post_cycle()
    assert calls == ["reflection"]


def test_a_cycle_never_calls_the_curriculum(tmp_path):
    """Measured 2026-11-25: a curriculum call after the 50th cycle held a trading round, and six
    basket buys, for 19 minutes. Maintenance, between rounds, is its only caller."""
    curriculum = _CountingCurriculum()
    daemon, _, _, _ = make_daemon_with_learning(tmp_path, curriculum_agent=curriculum)
    for _ in range(100):
        daemon.cycle_count += 1
        daemon._post_cycle()
    assert curriculum.calls == 0


def test_stop_boundary_before_symbol_entry_starts_no_new_cycle(tmp_path):
    loop = FakeLoop()
    daemon = AgentDaemon(config=config(tmp_path), loop=loop)
    daemon.stop()
    daemon._run_symbol("SPY")
    assert loop.symbols == []
    assert daemon.cycle_count == daemon.daily_cycle_count == 0


def test_stop_boundary_before_clock_entry_starts_no_new_broker_call(tmp_path, monkeypatch):
    calls = []
    scheduler = FakeScheduler(True)
    monkeypatch.setattr(scheduler, "should_trade_now", lambda: calls.append("clock") or True)
    daemon = AgentDaemon(config=config(tmp_path), loop=FakeLoop(), scheduler=scheduler)
    daemon.stop()
    assert not daemon._should_trade_now()
    assert calls == []


def test_startup_stop_boundary_skips_reconciliation_but_keeps_cleanup(tmp_path, monkeypatch):
    """Synthetic stop at the first heartbeat must not launch a broker stage."""
    calls = []

    class Reconciler(FakeReconciler):
        def reconcile(self):
            calls.append("broker-reconcile")
            return super().reconcile()

    cfg = config(tmp_path)
    loop = FakeLoop()
    daemon = AgentDaemon(config=cfg, loop=loop, startup_reconciler=Reconciler(True))
    release_lock = daemon._release_lock
    previous_signals = (signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGINT))

    def stop_at_startup(status, message):
        calls.append(status)
        if status == "RUNNING":
            daemon.stop()

    def release_and_record():
        release_lock()
        calls.append("lock-released")

    monkeypatch.setattr(daemon, "_heartbeat", stop_at_startup)
    monkeypatch.setattr(daemon, "_append_event", lambda *args, **kwargs: calls.append("reconcile-event"))
    monkeypatch.setattr(daemon, "_release_lock", release_and_record)
    assert daemon.run() == 0
    assert calls == ["RUNNING", "STOPPED", "lock-released"]
    assert loop.symbols == []
    assert not cfg.pidfile_path.exists()
    assert (signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGINT)) == previous_signals


def test_daemon_runs_cycles_and_writes_heartbeat(tmp_path):
    cfg = config(tmp_path, symbols=("SPY", "QQQ"), interval=0)
    loop = FakeLoop()
    daemon = AgentDaemon(config=cfg, loop=loop, sleep=lambda seconds: None)

    exit_code = daemon.run(max_cycles=2)

    assert exit_code == 0
    assert loop.symbols == ["SPY", "QQQ"]
    assert not cfg.pidfile_path.exists()
    heartbeat = HealthMonitor(cfg.heartbeat_path).read()
    assert heartbeat is not None
    assert heartbeat.status == "STOPPED"
    assert heartbeat.cycle_count == 2


def test_daemon_prevents_double_start(tmp_path):
    cfg = config(tmp_path)
    cfg.pidfile_path.write_text(str(os.getpid()), encoding="utf-8")
    daemon = AgentDaemon(config=cfg, loop=FakeLoop(), sleep=lambda seconds: None)

    try:
        daemon.run(max_cycles=1)
    except DaemonAlreadyRunningError:
        pass
    else:
        raise AssertionError("expected DaemonAlreadyRunningError")


def test_daemon_backoff_on_cycle_error(tmp_path):
    cfg = config(tmp_path, interval=0)
    daemon = AgentDaemon(config=cfg, loop=FailingLoop(), sleep=lambda seconds: None)

    daemon.run(max_cycles=1)

    heartbeat = HealthMonitor(cfg.heartbeat_path).read()
    assert heartbeat is not None
    assert heartbeat.error_count >= 1


def test_daemon_daily_cycle_limit_resets_on_new_day(tmp_path):
    cfg = replace(config(tmp_path, interval=0), max_daily_cycles=1)
    loop = FakeLoop()
    dates = [
        datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc),
        datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc),
    ]

    def now():
        return dates[-1]

    def sleep(seconds):
        dates.append(datetime(2026, 6, 11, 12, 0, tzinfo=timezone.utc))

    daemon = AgentDaemon(config=cfg, loop=loop, sleep=sleep, now=now)

    daemon.run(max_cycles=2)

    assert loop.symbols == ["SPY", "SPY"]
    assert daemon.cycle_count == 2
    assert daemon.daily_cycle_count == 1


def test_daemon_market_closed_does_not_consume_cycle(tmp_path):
    cfg = config(tmp_path, interval=0)
    loop = FakeLoop()
    daemon = AgentDaemon(config=cfg, loop=loop, sleep=lambda seconds: None, scheduler=FakeScheduler(False))

    daemon.run(max_cycles=1)

    assert loop.symbols == []
    assert daemon.cycle_count == 0
    assert daemon.daily_cycle_count == 0


def test_the_round_decides_what_can_change_every_time_and_rotates_the_rest():
    """Any symbol may appear; the ones that meet the bar get special attention.

    The bar is the system's own record rather than a list: a symbol qualifies when a serving
    strategy covers it or the account holds it, because in either case a decision there can change
    something. Everything else still appears - it rotates - but cannot set the cadence of the five
    that matter. Measured 2026-10-19: a 10-symbol round at 1.62 minutes per symbol decided every
    symbol about every 16 minutes.
    """
    from types import SimpleNamespace

    class Library:
        def __init__(self, symbols):
            self._specs = [
                SimpleNamespace(strategy_id="s-" + symbol, symbols=(symbol,), enabled=True, lifecycle="PROBATION")
                for symbol in symbols
            ]
        def list(self):
            return list(self._specs)

    daemon = AgentDaemon.__new__(AgentDaemon)
    daemon.strategy_library = Library(["SPY", "BIL", "TLT", "XLE"])
    daemon.daily_round_count = 0

    round_input = ["SPY", "BIL", "TLT", "XLB", "XLE", "XLF", "NVDA", "TQQQ", "VXX", "IBIT"]
    held = {"SPY", "BIL", "TLT", "XLE", "XLB"}

    seen_rest = set()
    for round_number in range(5):
        daemon.daily_round_count = round_number
        decided = daemon._prioritise_round(round_input, held)
        # The five that can change something are decided every round, without exception.
        assert {"SPY", "BIL", "TLT", "XLE", "XLB"} <= set(decided), decided
        # One rotating symbol beyond them, not the five the model and the operator also named.
        rest = [s for s in decided if s not in {"SPY", "BIL", "TLT", "XLE", "XLB"}]
        assert len(rest) == 1, decided
        seen_rest.add(rest[0])
    # Rotation is what keeps "any symbol may appear" true over a few rounds rather than in one.
    assert seen_rest == {"XLF", "NVDA", "TQQQ", "VXX", "IBIT"}, seen_rest


def test_every_configured_symbol_nothing_serves_is_decided_within_two_rounds_each():
    """The open check needs every configured symbol within the first hour.

    Measured 2026-11-20: XLE and XLF (configured, unserved, unheld) shared one discovery slot
    with the model's attention picks, chosen by `cycle_count % len(rest)`. XLF was first decided
    at 13:08 and the 10:30 check failed FIRST_ROUND_COVERAGE_MISSING. The picks below change
    every round, as they do live (synthetic lists, labelled as such).
    """
    from types import SimpleNamespace

    class Library:
        def list(self):
            return [SimpleNamespace(strategy_id="s-spy", symbols=("SPY",), enabled=True, lifecycle="PROBATION")]

    daemon = AgentDaemon.__new__(AgentDaemon)
    daemon.strategy_library = Library()
    daemon.config = SimpleNamespace(symbols=("BIL", "SPY", "TLT", "XLB", "XLE", "XLF"))
    held = {"SPY", "BIL", "TLT", "XLB"}
    pool = ["TQQQ", "AMD", "IBIT", "MU", "SOXX", "HYG", "AMZN", "SOXL", "AAPL", "NVDA"]
    picks_got_a_turn = False
    for seed in range(50):
        rng = random.Random(seed)
        first_seen: dict[str, int] = {}
        for round_number in range(4):
            daemon.daily_round_count = round_number
            # A live-sized cycle count, which must no longer decide the slot.
            daemon.cycle_count = 997 * seed + 8 * round_number
            picks = rng.sample(pool, rng.randint(1, 4))
            decided = daemon._prioritise_round(["BIL", "SPY", "TLT", "XLB", "XLE", "XLF", *picks], held)
            assert {"BIL", "SPY", "TLT", "XLB"} <= set(decided)
            discovery = [s for s in decided if s not in {"BIL", "SPY", "TLT", "XLB"}]
            assert len(discovery) == 1, decided
            first_seen.setdefault(discovery[0], round_number)
        # K = 2 configured-unserved symbols, so each within 2K = 4 rounds, whatever was picked.
        assert {"XLE", "XLF"} <= set(first_seen), (seed, first_seen)
        picks_got_a_turn |= bool(set(first_seen) - {"XLE", "XLF"})
    assert picks_got_a_turn


def test_the_curriculum_stage_fits_the_heartbeat_budget(tmp_path):
    """No single maintenance stage may outlive the staleness budget.

    Measured 2026-10-18: an idle Sunday daemon sat at heartbeat age 1,287s with the message
    "maintenance in progress" and a journal silent for twenty-one minutes, and `doctor` called it
    dead. The cause was arithmetic, not a hang - the curriculum stage makes two model calls, each
    allowed `CURRICULUM_TIMEOUT_S`, and at 600s one stage could reach 1,200s against a 900s budget.

    This pins the relationship rather than the number, so raising either side has to be argued
    against the other instead of discovered in production.
    """
    from autopoiesis.llm_decision import CURRICULUM_TIMEOUT_S

    budget = config(tmp_path).stale_after_seconds
    # Two calls per curriculum stage: the task, then the strategy spec for the kind it named.
    worst_stage = 2 * CURRICULUM_TIMEOUT_S
    assert worst_stage < budget, (
        f"a curriculum stage can take {worst_stage}s against a {budget}s staleness budget; a "
        "maintenance pass that outlives the budget is reported as a dead daemon"
    )


def test_maintenance_beats_after_each_stage(tmp_path):
    """The heartbeat must mean work advanced, not merely that a pass began.

    Without this, a pass whose stages block on the network reports "maintenance in progress" for
    twenty minutes and is indistinguishable from a hang - which is exactly what `doctor` reported
    on 2026-10-18, and it was right to, because nothing said otherwise.
    """
    daemon = AgentDaemon.__new__(AgentDaemon)
    statuses: list[str] = []
    for name, value in (
        ("config", config(tmp_path, interval=1)),
        ("_heartbeat", lambda status, message: statuses.append(message)),
        ("_stop_requested", False),
        ("journal", None),
        ("knowledge_admission", None),
        ("reflection_memory", None),
        ("curriculum_agent", None),
        ("last_maintenance_at", None),
        ("last_evidence_at", None),
        ("_appended", []),
        ("_resolve_unresolved_submissions", lambda: 0),
        ("_resolve_pending_fills", lambda: 0),
        ("_latest_evidence_batch", lambda: None),
        ("_ingest_broker_evidence", lambda: None),
        ("_manage_strategy_lifecycle", lambda **kwargs: None),
        ("now", lambda: datetime.now(tz=timezone.utc)),
    ):
        setattr(daemon, name, value)

    daemon._maintenance()

    assert statuses[0] == "maintenance in progress", statuses
    for expected in ("submission resolution", "fill resolution", "broker evidence", "lifecycle"):
        assert any(expected in message for message in statuses), (expected, statuses)
    # The count is the point: a pass that beats once cannot report progress through a long stage.
    assert len(statuses) >= 5, statuses


def test_a_closed_market_beats_again_after_waking(tmp_path):
    """The gap between beats must be the wait, not the wait plus the maintenance that follows it.

    Measured 2026-10-18 on an idle Sunday daemon: `doctor` reported it dead at age 969s, and the
    arithmetic is the whole story. The scheduler caps a closed-market sleep at 75% of the staleness
    budget - 675s of 900s - precisely so a slow maintenance pass can overrun, but that leaves 225s
    for the overrun and the pass was taking about 294s. So the gap between beats was
    675 + 294 = 969s, over a threshold of 900, for a process that was alive and correctly parked.

    Beating on waking makes the longest gap `max(sleep, maintenance)` instead of their sum. It does
    not blind the check: a daemon that genuinely wedges still goes stale, because `_maintenance`
    beats on entry and this beat only lands once the wait is over.
    """
    cfg = config(tmp_path, interval=0)
    statuses: list[tuple[str, str]] = []
    daemon = AgentDaemon(
        config=cfg,
        loop=FakeLoop(),
        # Waking is what the test needs to observe, so the wait ends by asking the daemon to stop.
        sleep=lambda seconds: setattr(daemon, "_stop_requested", True),
        scheduler=FakeScheduler(False),
    )
    daemon._heartbeat = lambda status, message: statuses.append((status, message))

    daemon.run()

    messages = [message for _, message in statuses]
    assert "market closed; maintenance only" in messages, messages
    assert "market closed; woke for maintenance" in messages, messages
    # The beat that matters is the one the wait is followed by, not merely one that exists.
    assert messages.index("market closed; woke for maintenance") == (
        messages.index("market closed; maintenance only") + 1
    ), messages


def test_daemon_market_closed_runs_maintenance_without_trading(tmp_path):
    cfg = replace(config(tmp_path, interval=0), maintenance_interval_seconds=1, evidence_interval_seconds=1, reflection_interval_seconds=1)
    journal = JsonlJournal(cfg.journal_path)
    evidence_provider = FakeEvidenceProvider()
    reflection_memory = ReflectionMemory(tmp_path / "reflection.json")
    daemon = AgentDaemon(
        config=cfg,
        loop=FakeLoop(journal=journal),
        sleep=lambda seconds: None,
        scheduler=FakeScheduler(False),
        journal=journal,
        broker_evidence_provider=evidence_provider,
        reflection_memory=reflection_memory,
    )

    daemon.run(max_cycles=1)

    assert daemon.loop.symbols == []
    assert evidence_provider.calls == 1
    event_types = [event.event_type for event in journal.read_events()]
    assert "BROKER_EVIDENCE_INGESTED" in event_types
    assert "PNL_EVIDENCE_RECORDED" in event_types
    assert "PROFIT_TARGET_CHECKED" in event_types
    assert reflection_memory.load().evaluation["pnl_evidence"] == "broker_portfolio_history_verified"
    # The journal keeps the derived report without its cumulative lists (2026-11-20: they
    # were 91% of a 1,451 MB journal); the in-memory evaluation keeps them.
    pnl_event = [e for e in journal.read_events() if e.event_type == "PNL_EVIDENCE_RECORDED"][-1]
    assert not {"fill_attributions", "closed_lots", "open_lots"} & set(pnl_event.payload["pnl"])
    assert {"closed_lots_count", "open_lots_count"} <= set(pnl_event.payload["pnl"])
    assert len(pnl_event.payload["full_report_sha256"]) == 64
    assert "strategy_metrics" not in pnl_event.payload
    assert "closed_lots" in reflection_memory.load().evaluation["pnl"]


@pytest.mark.parametrize("return_pct", [None, 0.11, 0.02, -0.11, 2.0])
def test_synthetic_account_target_is_unproven_and_deduplicated(tmp_path, return_pct):
    """Synthetic broker-shaped account history cannot attribute returns to the agent."""
    cfg = replace(config(tmp_path), profit_target_return_pct=1.25)
    journal = JsonlJournal(cfg.journal_path)
    daemon = AgentDaemon(config=cfg, loop=FakeLoop(), journal=journal)
    evidence = None
    if return_pct is not None:
        now = datetime.now(tz=timezone.utc)
        evidence = BrokerEvidenceBatch(
            generated_at=now, window_start=now, window_end=now,
            portfolio_history=(PortfolioHistoryPoint(
                timestamp=now, equity=100_000, profit_loss=0, profit_loss_pct=return_pct,
            ),),
        )
    daemon._verify_profit_target(evidence)
    daemon._verify_profit_target(evidence)
    events = journal.read_events("PROFIT_TARGET_CHECKED")
    assert len(events) == 1
    assert events[0].status == "SKIPPED"
    payload = events[0].payload
    assert payload["status"] == "unproven"
    assert payload["comparison_status"] == "UNKNOWN"
    assert "agent allocation" in payload["comparison_reason"]
    assert "aligned rolling equity" in payload["comparison_reason"]
    assert payload["satisfied"] is False
    assert payload["target_daily_return_pct"] == 1.25
    assert payload["account_return_pct"] == return_pct
    assert payload["account_return_scope"] == "account_only_diagnostic"
    assert payload["paper_only"] is True


def test_daemon_market_open_runs_cycle(tmp_path):
    cfg = config(tmp_path, interval=0)
    loop = FakeLoop()
    daemon = AgentDaemon(config=cfg, loop=loop, sleep=lambda seconds: None, scheduler=FakeScheduler(True))

    daemon.run(max_cycles=1)

    assert loop.symbols == ["SPY"]
    assert daemon.cycle_count == 1


def test_daemon_startup_reconciliation_failure_stops_before_cycle(tmp_path):
    cfg = config(tmp_path, interval=0)
    journal = JsonlJournal(cfg.journal_path)
    reconciler = FakeReconciler(False)
    loop = FakeLoop(journal=journal)
    daemon = AgentDaemon(
        config=cfg,
        loop=loop,
        sleep=lambda seconds: None,
        journal=journal,
        startup_reconciler=reconciler,
    )

    exit_code = daemon.run(max_cycles=1)

    assert exit_code == 1
    assert reconciler.calls == 1
    assert loop.symbols == []
    assert journal.read_events("ORDER_RECONCILIATION_REVIEWED")[0].status == "FAILED"


def test_daemon_startup_reconciliation_success_allows_cycle(tmp_path):
    cfg = config(tmp_path, interval=0)
    journal = JsonlJournal(cfg.journal_path)
    reconciler = FakeReconciler(True)
    loop = FakeLoop(journal=journal)
    daemon = AgentDaemon(
        config=cfg,
        loop=loop,
        sleep=lambda seconds: None,
        journal=journal,
        startup_reconciler=reconciler,
    )

    exit_code = daemon.run(max_cycles=1)

    assert exit_code == 0
    assert loop.symbols == ["SPY"]
    assert journal.read_events("ORDER_RECONCILIATION_REVIEWED")[0].status == "SUCCESS"


def _one_cycle_then_curriculum(daemon) -> None:
    """One cycle, then the proposal a later hourly maintenance pass makes after seeing it."""
    daemon.run(max_cycles=1)
    daemon._curriculum_proposal()


def make_daemon_with_learning(tmp_path, *, curriculum_agent=None, reflection_memory=None):
    cfg = config(tmp_path, interval=0)
    journal = JsonlJournal(cfg.journal_path)
    reflection_memory = reflection_memory or ReflectionMemory(tmp_path / "reflection.json")
    strategy_library = StrategyLibrary(cfg.strategy_dir)
    loop = FakeLoop(journal=journal)
    guardian = Guardian(allowlist=cfg.allowlist, max_position_value=cfg.max_position_value, max_daily_loss=cfg.max_daily_loss)
    daemon = AgentDaemon(
        config=cfg,
        loop=loop,
        sleep=lambda seconds: None,
        journal=journal,
        reflection_memory=reflection_memory,
        strategy_library=strategy_library,
        curriculum_agent=curriculum_agent or StructuredCurriculumAgent(),
        strategy_admission=StrategyAdmission(guardian=guardian, strategy_library=strategy_library),
        reflect_every=1,
    )
    return daemon, journal, reflection_memory, strategy_library


def test_daemon_reflects_runs_curriculum_and_records_events(tmp_path):
    daemon, journal, reflection_memory, strategy_library = make_daemon_with_learning(tmp_path)

    _one_cycle_then_curriculum(daemon)

    reflection = reflection_memory.load()
    assert reflection is not None
    assert reflection.window_cycles == 1
    assert [strategy.strategy_id for strategy in strategy_library.list()] == ["fallback-tiny-fixed-size", "hold-baseline"]
    events = journal.read_events()
    event_types = [event.event_type for event in events]
    assert "REFLECTION_GENERATED" in event_types
    assert "STRATEGY_EVALUATION_RECORDED" in event_types
    assert "CURRICULUM_PROPOSED" in event_types
    evaluation = [e for e in events if e.event_type == "STRATEGY_EVALUATION_RECORDED"][-1]
    assert "closed_lots" not in evaluation.payload["pnl"]
    assert all("source_cycle_ids" not in row for row in evaluation.payload["strategy_metrics"].values())
    assert len(evaluation.payload["full_report_sha256"]) == 64
    admission = [event for event in events if event.event_type == "STRATEGY_ADMISSION_REVIEWED"][-1]
    assert admission.status == "ACCEPTED"
    assert admission.strategy_id == "fallback-tiny-fixed-size"


def test_daemon_records_rejected_curriculum_strategy(tmp_path):
    from autopoiesis.models import CurriculumTask, StrategySpec

    class BadCurriculum:
        def propose(self, **kwargs):
            return CurriculumTask(
                task_id="bad-strategy",
                task_type="STRATEGY_SPEC",
                summary="try non-allowlisted strategy",
                strategy_spec=StrategySpec(
                    strategy_id="bad-tsla",
                    name="Bad TSLA",
                    kind="HOLD_BASELINE",
                    symbols=("TSLA",),
                    parameters={},
                    max_position_value=100,
                    created_at=datetime.now(tz=timezone.utc),
                    rationale="test rejection",
                ),
                rationale="test",
            )

    daemon, journal, _, strategy_library = make_daemon_with_learning(tmp_path, curriculum_agent=BadCurriculum())

    daemon.run(max_cycles=1)

    assert strategy_library.list() == []
    admission = [event for event in journal.read_events() if event.event_type == "STRATEGY_ADMISSION_REVIEWED"][-1]
    assert admission.status == "REJECTED"
    assert admission.strategy_id == "bad-tsla"
    assert admission.payload["accepted"] is False
    assert "allowlist" in admission.message


def test_daemon_records_proposal_when_transport_returns_unrelated_json(tmp_path):
    agent = StructuredCurriculumAgent(transport=lambda context: '{"temperature": 0.2}')
    daemon, journal, _, strategy_library = make_daemon_with_learning(tmp_path, curriculum_agent=agent)

    _one_cycle_then_curriculum(daemon)

    assert not journal.read_events("CURRICULUM_FAILED")
    assert journal.read_events("CURRICULUM_PROPOSED")
    assert [strategy.strategy_id for strategy in strategy_library.list()] == ["fallback-tiny-fixed-size", "hold-baseline"]


def test_daemon_records_reflection_failure(tmp_path):
    failing_memory = FailingReflectionMemory(tmp_path / "reflection.json")
    daemon, journal, _, _ = make_daemon_with_learning(tmp_path, reflection_memory=failing_memory)

    daemon.run(max_cycles=1)

    events = journal.read_events("REFLECTION_FAILED")
    assert events
    assert all(event.status == "FAILED" for event in events)
    assert events[-1].payload["error_type"] == "RuntimeError"


def test_daemon_records_curriculum_failure(tmp_path):
    daemon, journal, _, _ = make_daemon_with_learning(tmp_path, curriculum_agent=FailingCurriculum())

    daemon.run(max_cycles=1)

    events = journal.read_events("CURRICULUM_FAILED")
    assert events
    assert all(event.status == "FAILED" for event in events)
    assert events[-1].payload["error_type"] == "RuntimeError"


@pytest.mark.parametrize(
    ("stop_at", "proposal_count", "admission_count"),
    [
        ("entry", 0, 0),
        ("reflection", 0, 0),
        ("strategies", 0, 0),
        ("summary", 0, 0),
        ("lesson", 0, 0),
        ("rejections", 0, 0),
        ("book", 0, 0),
        ("market", 0, 0),
        ("proposal", 1, 0),
        ("proposal_audit", 1, 0),
        # Prices and results are first read by the probation-capacity check, which runs
        # before the model call so a full queue costs no call (2026-11-10); a stop there
        # therefore precedes the proposal.
        ("prices", 0, 0),
        ("set_prices", 0, 0),
        ("results", 0, 0),
        ("admission", 1, 1),
        ("admission_audit", 1, 1),
    ],
)
def test_curriculum_stop_boundary_preserves_completed_audits(
    tmp_path, monkeypatch, stop_at, proposal_count, admission_count
):
    """Synthetic stage stops retain real local results without starting later stages."""
    task = CurriculumTask(
        task_id="synthetic-stop-task", task_type="STRATEGY_SPEC",
        summary="synthetic boundary proposal", rationale="synthetic fixture",
        strategy_spec=synthetic_spec("synthetic-stop-strategy"),
    )
    calls = []

    class SyntheticCurriculum:
        def propose(self, **kwargs):
            calls.append(("proposal", daemon._stop_requested))
            if stop_at == "proposal":
                daemon.stop()
            return task

    daemon, journal, memory, library = make_daemon_with_learning(
        tmp_path, curriculum_agent=SyntheticCurriculum()
    )
    daemon.loop.run_once("SPY")
    daemon._reflect()
    admission = daemon.strategy_admission
    original_admit = admission.admit
    original_append = daemon._append_event
    original_lesson = daemon._record_no_exploration_lesson
    lesson_calls = []

    def lesson(summary):
        lesson_calls.append(daemon._stop_requested)
        original_lesson(summary)

    def admit(*args, **kwargs):
        calls.append(("admission", daemon._stop_requested))
        result = original_admit(*args, **kwargs)
        if stop_at == "admission":
            daemon.stop()
        return result

    def append(event_type, **kwargs):
        original_append(event_type, **kwargs)
        if (stop_at, event_type) in {
            ("proposal_audit", "CURRICULUM_PROPOSED"),
            ("admission_audit", "STRATEGY_ADMISSION_REVIEWED"),
        }:
            daemon.stop()

    monkeypatch.setattr(admission, "admit", admit)
    monkeypatch.setattr(daemon, "_append_event", append)
    monkeypatch.setattr(daemon, "_record_no_exploration_lesson", lesson)
    monkeypatch.setattr(
        daemon, "_screen_candidate",
        lambda strategy_id: calls.append(("screen", daemon._stop_requested)),
    )
    preparations = {
        "reflection": (memory, "load"),
        "strategies": (library, "list"),
        "summary": (daemon, "_recent_exploration_summary"),
        "lesson": (daemon, "_record_no_exploration_lesson"),
        "rejections": (daemon, "_recent_rejections"),
        "book": (daemon, "_open_book"),
        "market": (daemon, "_last_market"),
        "prices": (daemon, "_last_known_prices"),
        "set_prices": (admission, "set_market_prices"),
        "results": (daemon, "_strategy_results"),
    }
    if stop_at in preparations:
        owner, method = preparations[stop_at]
        original = getattr(owner, method)

        def stop_after_preparation(*args, **kwargs):
            result = original(*args, **kwargs)
            daemon.stop()
            return result

        monkeypatch.setattr(owner, method, stop_after_preparation)
    elif stop_at == "entry":
        daemon.stop()

    daemon._curriculum_proposal()

    expected_calls = [("proposal", False)] if proposal_count else []
    if admission_count:
        expected_calls.append(("admission", False))
    assert calls == expected_calls
    assert lesson_calls == (
        [] if stop_at in {"entry", "reflection", "strategies", "summary"} else [False]
    )
    proposals = journal.read_events("CURRICULUM_PROPOSED")
    admissions = journal.read_events("STRATEGY_ADMISSION_REVIEWED")
    assert len(proposals) == proposal_count
    assert len(admissions) == admission_count
    assert not journal.read_events("CURRICULUM_FAILED")
    if proposals:
        assert proposals[0].status == "SUCCESS"
        assert proposals[0].task_id == task.task_id
        assert proposals[0].strategy_id == task.strategy_spec.strategy_id
    if admissions:
        assert admissions[0].status == "ACCEPTED"
        assert admissions[0].payload["accepted"] is True
    assert [spec.strategy_id for spec in library.list()] == (
        [task.strategy_spec.strategy_id] if admission_count else []
    )


@pytest.mark.parametrize("stop_at", ["transport", "backoff", "retry_context", "none", "exhausted"])
def test_curriculum_transport_retry_respects_stop_boundary(tmp_path, monkeypatch, stop_at):
    """Synthetic transport failures exercise the actual structured agent's retry path."""
    spec = synthetic_spec("synthetic-retry-strategy").model_copy(update={
        "kind": "FIXED_SIZE", "parameters": {"action": "BUY", "quantity": 1, "confidence": 0.6},
    })
    task = CurriculumTask(
        task_id="synthetic-retry-task", task_type="STRATEGY_SPEC",
        summary="synthetic retry proposal", rationale="synthetic fixture", strategy_spec=spec,
    )
    calls = []
    waits = []
    screens = []

    def transport(context):
        calls.append(daemon._stop_requested)
        if len(calls) == 1 or stop_at == "exhausted":
            if stop_at == "transport":
                daemon.stop()
            raise TimeoutError("synthetic transport timeout")
        return task.model_dump_json()

    daemon, journal, _, library = make_daemon_with_learning(
        tmp_path, curriculum_agent=StructuredCurriculumAgent(transport=transport)
    )
    daemon.loop.run_once("SPY")
    daemon._reflect()

    def backoff(seconds):
        waits.append((seconds, daemon._stop_requested))
        if stop_at == "backoff":
            daemon.stop()

    daemon.sleep = backoff
    monkeypatch.setattr(daemon, "_screen_candidate", lambda strategy_id: screens.append(strategy_id))
    original_rejections = daemon._recent_rejections

    def rejections():
        result = original_rejections()
        if stop_at == "retry_context" and calls:
            daemon.stop()
        return result

    monkeypatch.setattr(daemon, "_recent_rejections", rejections)

    daemon._curriculum_proposal()

    if stop_at in {"transport", "backoff", "retry_context"}:
        expected_calls = [False]
    elif stop_at == "exhausted":
        expected_calls = [False, False]
    else:
        expected_calls = [False, False, False]
    assert calls == expected_calls
    assert waits == ([] if stop_at == "transport" else [(5, False)])
    if stop_at == "none":
        assert not journal.read_events("CURRICULUM_FAILED")
        assert len(journal.read_events("CURRICULUM_PROPOSED")) == 1
        reviewed = journal.read_events("STRATEGY_ADMISSION_REVIEWED")
        assert len(reviewed) == 2
        assert reviewed[0].status == "REJECTED"
        assert reviewed[0].message == "curriculum progression requires HOLD_BASELINE before trading skills"
        assert library.list() == []
        assert screens == [spec.strategy_id]
    else:
        failures = journal.read_events("CURRICULUM_FAILED")
        assert len(failures) == 1
        assert failures[0].status == "FAILED"
        assert failures[0].message == "synthetic transport timeout"
        assert failures[0].payload["error_type"] == "TimeoutError"
        assert not journal.read_events("CURRICULUM_PROPOSED")
        assert not journal.read_events("STRATEGY_ADMISSION_REVIEWED")
        assert library.list() == []
        assert screens == []


def test_daemon_computes_recent_no_exploration_summary(tmp_path):
    cfg = config(tmp_path, interval=0)
    journal = JsonlJournal(cfg.journal_path)
    loop = FakeLoop(journal=journal, strategy_id="hold-strategy")
    daemon = AgentDaemon(config=cfg, loop=loop, sleep=lambda seconds: None, journal=journal)

    daemon.run(max_cycles=1)

    summary = daemon._recent_exploration_summary()
    assert summary["no_exploration"] is True
    assert summary["market_open_cycles"] == 1
    assert summary["action_counts"] == {"HOLD": 1}
    assert summary["submitted_orders"] == 0
    assert summary["intended_notional"] == 0
    assert summary["strategy_ids"] == ["hold-strategy"]


def test_daemon_no_exploration_summary_turns_false_on_buy_intent(tmp_path):
    cfg = config(tmp_path, interval=0)
    journal = JsonlJournal(cfg.journal_path)
    snapshot = DataSnapshot(
        symbol="SPY",
        timestamp=datetime.now(tz=timezone.utc),
        market_open=True,
        last_price=100,
        source="alpaca",
        account=AccountSnapshot(equity=100_000, cash=100_000, buying_power=100_000, portfolio_value=100_000, daily_loss=0),
    )
    journal.append(
        CycleRecord(
            cycle_id="buy-cycle",
            snapshot=snapshot,
            decision=TradeDecision(symbol="SPY", action="BUY", quantity=1, confidence=0.7, rationale="test", strategy_id="buy-strategy"),
            guardian=GuardianResult(approved=True, reason="approved"),
            execution=ExecutionResult(status="SKIPPED", order_id=None, filled_quantity=0, message="test"),
            strategy_id="buy-strategy",
        )
    )
    daemon = AgentDaemon(config=cfg, loop=FakeLoop(journal=journal), sleep=lambda seconds: None, journal=journal)

    summary = daemon._recent_exploration_summary()

    assert summary["no_exploration"] is False
    assert summary["buy_sell_intent_count"] == 1
    assert summary["intended_notional"] == 100


def test_daemon_passes_exploration_summary_to_curriculum(tmp_path):
    curriculum = CapturingCurriculum()
    daemon, journal, _, _ = make_daemon_with_learning(tmp_path, curriculum_agent=curriculum)

    _one_cycle_then_curriculum(daemon)

    assert curriculum.kwargs is not None
    summary = curriculum.kwargs["recent_exploration_summary"]
    assert summary["no_exploration"] is True
    assert summary["window_cycles"] == 1
    assert curriculum.kwargs["guardian_max_position_value"] == daemon.config.max_position_value
    event = journal.read_events("CURRICULUM_PROPOSED")[-1]
    assert event.payload["recent_exploration_summary"]["no_exploration"] is True


@pytest.mark.parametrize(
    ("latest_positions", "expected"),
    [
        ((), []),
        ((PositionSnapshot(symbol="ZERO", quantity=0, market_value=0),), []),
        (
            (PositionSnapshot(symbol="QQQ", quantity=-0.5, market_value=-100.125),),
            [{"symbol": "QQQ", "quantity": -0.5, "market_value": -100.12}],
        ),
        (
            (
                PositionSnapshot(symbol="QQQ", quantity=-0.5, market_value=-100.125),
                PositionSnapshot(symbol="AAPL", quantity=0.25, market_value=50.126),
                PositionSnapshot(symbol="ZERO", quantity=0, market_value=0),
            ),
            [
                {"symbol": "QQQ", "quantity": -0.5, "market_value": -100.12},
                {"symbol": "AAPL", "quantity": 0.25, "market_value": 50.13},
            ],
        ),
    ],
    ids=["flat", "zero-only", "short-only", "short-before-fractional-long"],
)
def test_open_book_uses_latest_snapshot_alone(tmp_path, latest_positions, expected):
    """Synthetic snapshots in an isolated real journal; no broker evidence claim."""
    cfg = config(tmp_path)
    journal = JsonlJournal(cfg.journal_path)
    record = FakeLoop().run_once("SPY")
    old_snapshot = record.snapshot.model_copy(update={
        "positions": (PositionSnapshot(symbol="SPY", quantity=2, market_value=200),),
    })
    journal.append(record.model_copy(update={"snapshot": old_snapshot}))
    journal.append(record.model_copy(update={
        "cycle_id": "latest-synthetic-cycle",
        "snapshot": record.snapshot.model_copy(update={"positions": latest_positions}),
    }))
    daemon = AgentDaemon(config=cfg, loop=FakeLoop(), journal=journal)

    assert daemon._open_book() == expected


@pytest.mark.parametrize("with_journal", [False, True], ids=["no-journal", "no-history"])
def test_open_book_without_recorded_snapshot_is_empty(tmp_path, with_journal):
    """Synthetic isolated setup must not invent a recorded account book."""
    cfg = config(tmp_path)
    journal = JsonlJournal(cfg.journal_path) if with_journal else None
    daemon = AgentDaemon(config=cfg, loop=FakeLoop(), journal=journal)

    assert daemon._open_book() == []


def test_open_book_requests_one_record_without_read_all(tmp_path, monkeypatch):
    """Assert bounded result request, not a journal I/O or timing benchmark."""
    cfg = config(tmp_path)
    journal = JsonlJournal(cfg.journal_path)
    journal.append(FakeLoop().run_once("SPY"))
    daemon = AgentDaemon(config=cfg, loop=FakeLoop(), journal=journal)
    requested = []
    last_n = journal.last_n

    def capture_last_n(n):
        requested.append(n)
        return last_n(n)

    def forbidden_read_all():
        pytest.fail("current account context must not request all historical cycles")

    monkeypatch.setattr(journal, "last_n", capture_last_n)
    monkeypatch.setattr(journal, "read_all", forbidden_read_all)

    assert daemon._open_book() == []
    assert requested == [1]


# --- the counterfactual ledger is a ledger, not a repeated dump --------------


def _scored_cycle(cycle_id, *, price, horizon_price, hours_ago=48):
    """A BUY decision, plus a later cycle that supplies its counterfactual horizon quote.

    Both are `CycleRecord`s because that is what the daemon journals: the quote is
    observed by a later cycle, not injected. Returns a 2-tuple so a caller can append
    only the decision and leave the row PENDING.
    """
    from datetime import timedelta

    decided = datetime.now(tz=timezone.utc).replace(microsecond=0) - timedelta(hours=hours_ago)
    snapshot = DataSnapshot(
        symbol="SPY",
        timestamp=decided,
        market_open=True,
        last_price=price,
        source="alpaca",
        account=AccountSnapshot(
            equity=100_000, cash=100_000, buying_power=100_000, portfolio_value=100_000, daily_loss=0
        ),
    )

    def _record(cid, snap):
        spec = _spec("s1").model_copy(update={"parameters": {"action": "BUY", "quantity": 1, "confidence": .7}})
        return CycleRecord(
            cycle_id=cid,
            snapshot=snap,
            decision=TradeDecision(
                symbol="SPY", action="BUY", quantity=1, confidence=0.7, rationale="t", strategy_id="s1", strategy_provenance=capture(spec)
            ),
            guardian=GuardianResult(approved=True, reason="approved"),
            execution=ExecutionResult(
                status="SUBMITTED", order_id="o", filled_quantity=0, message="submitted"
            ),
            strategy_id="s1",
        )

    quote = snapshot.model_copy(
        update={"timestamp": decided + timedelta(hours=hours_ago), "last_price": horizon_price}
    )
    return _record(cycle_id, snapshot), _record(f"{cycle_id}-quote", quote)


def _rows(journal):
    out = {}
    for event in journal.read_events("COUNTERFACTUAL_EVALUATED"):
        for row in event.payload.get("rows", []):
            out[row["cycle_id"]] = row["verdict"]
    return out


def test_a_repeat_pass_with_nothing_new_journals_nothing(tmp_path):
    """The defect: every pass re-appended the whole ledger.

    356 events carried 210,473 rows to describe 720 distinct decisions, 99% of them
    re-records. That is 55% of the journal and it grew ~186KB every fifteen minutes,
    and the screen re-read all of it every pass to answer a question about a fixed
    720 decisions.
    """
    daemon, journal = _screening_daemon(tmp_path)

    decision, quote = _scored_cycle("c1", price=100.0, horizon_price=101.0)
    journal.append(decision)
    journal.append(quote)

    daemon._record_counterfactuals(_events=journal.read_events("COUNTERFACTUAL_EVALUATED"))
    first = journal.read_events("COUNTERFACTUAL_EVALUATED")
    assert len(first) == 1
    first_rows = {row["cycle_id"]: row["verdict"] for row in first[0].payload["rows"]}
    assert "c1" in first_rows

    # Nothing about the market or the decisions changed.
    daemon._record_counterfactuals(_events=journal.read_events("COUNTERFACTUAL_EVALUATED"))
    again = journal.read_events("COUNTERFACTUAL_EVALUATED")

    assert len(again) == len(first), "a pass with no new or changed verdict must journal nothing"
    assert _rows(journal) == first_rows, "the union of rows must be unchanged"


def test_a_pending_row_is_rejournalled_once_it_resolves(tmp_path):
    """The rule is "new or changed", not "not seen before".

    A PENDING row is not a claim about the outcome - its horizon has not elapsed - so
    suppressing it on sight would strand the decision as PENDING forever and the
    screen would never learn what happened.
    """
    cfg = config(tmp_path, interval=0)
    journal = JsonlJournal(cfg.journal_path)
    daemon = AgentDaemon(config=cfg, loop=FakeLoop(journal=journal), sleep=lambda s: None, journal=journal)

    decision, quote = _scored_cycle("c-pending", price=100.0, horizon_price=105.0)
    journal.append(decision)  # the horizon quote has not been observed yet

    daemon._record_counterfactuals(_events=journal.read_events("COUNTERFACTUAL_EVALUATED"))
    assert len(journal.read_events("COUNTERFACTUAL_EVALUATED")) == 1
    assert _rows(journal)["c-pending"] == "PENDING"

    # The later cycle arrives and supplies the price the horizon was waiting for.
    journal.append(quote)

    daemon._record_counterfactuals(_events=journal.read_events("COUNTERFACTUAL_EVALUATED"))
    resolved = journal.read_events("COUNTERFACTUAL_EVALUATED")

    assert len(resolved) == 2, "a resolved verdict is a change and must be journalled"
    assert _rows(journal)["c-pending"] != "PENDING"


def _screening_daemon(tmp_path):
    """A daemon whose library holds one strategy, so the screen has something to judge."""
    cfg = config(tmp_path, interval=0)
    journal = JsonlJournal(cfg.journal_path)
    library = StrategyLibrary(cfg.strategy_dir)
    library.save(
        StrategySpec(
            strategy_id="s1",
            name="s1",
            kind="FIXED_SIZE",
            symbols=("SPY",),
            parameters={"action": "BUY", "quantity": 1, "confidence": 0.7},
            max_position_value=1000,
            enabled=True,
            lifecycle="PROBATION",
            created_at=datetime.now(tz=timezone.utc),
            rationale="test",
        )
    )
    daemon = AgentDaemon(
        config=cfg,
        loop=FakeLoop(journal=journal),
        sleep=lambda s: None,
        journal=journal,
        strategy_library=library,
    )
    return daemon, journal


def _screen_payloads(journal):
    return {
        e.strategy_id: e.payload
        for e in journal.read_events("OFFLINE_VALIDATION_COMPLETED")
    }


def _record_and_screen(daemon, journal):
    """One maintenance-shaped step: record the ledger, then screen against it."""
    cf = journal.read_events("COUNTERFACTUAL_EVALUATED")
    daemon._record_counterfactuals(_events=cf)
    daemon._screen_all_strategies(
        _events=journal.read_events("COUNTERFACTUAL_EVALUATED"),
        _validation=journal.read_events("OFFLINE_VALIDATION_COMPLETED"),
    )


def _losing_cycles(journal, ids):
    """BUY decisions that lose money, so they score FALSE_TRADE rather than NEUTRAL.

    NEUTRAL means the move did not clear cost, and `validate` excludes it from
    `scored` - so a fixture of neutrals would leave the field the promotion gate reads
    unmoved and the test would pass without exercising anything.

    Prices vary per cycle because `_price_series` collapses consecutive identical
    quotes: three cycles all pricing SPY at 101.0 are one observation, not three.
    """
    for i, cid in enumerate(ids):
        decision, quote = _scored_cycle(cid, price=101.0 + i, horizon_price=100.0 + i)
        journal.append(decision)
        journal.append(quote)


def test_an_unchanged_verdict_is_not_screened_again(tmp_path):
    """The defect, in the shape the screen had: 48 duplicate events per pass.

    9661 of 9832 OFFLINE_VALIDATION_COMPLETED events on record repeated the previous
    verdict unchanged for the same strategy. The verdict is a pure function of the
    strategy's recorded decisions, so a pass that changed no decision cannot have
    changed the verdict.
    """
    daemon, journal = _screening_daemon(tmp_path)
    _losing_cycles(journal, ["c1", "c2", "c3"])

    _record_and_screen(daemon, journal)
    first = journal.read_events("OFFLINE_VALIDATION_COMPLETED")
    assert len(first) == 1
    assert first[0].payload["scored"] == 3, "the fixture must produce scored decisions"
    recorded = _screen_payloads(journal)

    # Same journal, same decisions: the screen must produce the same payload and
    # therefore must not add another record of it.
    _record_and_screen(daemon, journal)

    assert len(journal.read_events("OFFLINE_VALIDATION_COMPLETED")) == len(first)
    assert _screen_payloads(journal) == recorded


def test_a_changed_verdict_is_screened_again(tmp_path):
    """The complement, and the one that would be dangerous to lose.

    A strategy crossing the ten-scored threshold can keep the same verdict name - the
    payload's `scored` count moves while `verdict` stays INCONCLUSIVE - and the
    promotion gate reads `scored`. Suppressing on the verdict alone would strand a
    strategy just below the bar forever.
    """
    daemon, journal = _screening_daemon(tmp_path)
    _losing_cycles(journal, ["c1", "c2", "c3"])

    _record_and_screen(daemon, journal)
    before = dict(journal.read_events("OFFLINE_VALIDATION_COMPLETED")[-1].payload)
    assert before["scored"] == 3
    assert before["verdict"] == "INCONCLUSIVE_INSUFFICIENT_EVIDENCE"

    _losing_cycles(journal, ["c4", "c5", "c6", "c7"])
    _record_and_screen(daemon, journal)
    after = journal.read_events("OFFLINE_VALIDATION_COMPLETED")

    assert len(after) == 2, "new decisions must produce a new screen record"
    assert after[-1].payload["scored"] == 7, "and the count the promotion gate reads must move"
    assert after[-1].payload["verdict"] == before["verdict"], (
        "the verdict name is unchanged here, which is the case a verdict-only "
        "comparison would have wrongly suppressed"
    )


def test_the_screen_still_sees_every_decision_when_events_are_incremental(tmp_path):
    """The load-bearing property: consumers union across events, so splitting the
    ledger into per-pass increments cannot change what the screen reads."""
    from autopoiesis import offline_validation

    daemon, journal = _screening_daemon(tmp_path)

    for i in range(3):
        decision, quote = _scored_cycle(f"c{i}", price=100.0 + i, horizon_price=101.0 + i)
        journal.append(decision)
        journal.append(quote)

    daemon._record_counterfactuals(_events=journal.read_events("COUNTERFACTUAL_EVALUATED"))
    events = journal.read_events("COUNTERFACTUAL_EVALUATED")
    rows_in_first_event = len(events[0].payload["rows"])

    # A second pass over the same journal adds nothing.
    daemon._record_counterfactuals(_events=journal.read_events("COUNTERFACTUAL_EVALUATED"))
    assert len(journal.read_events("COUNTERFACTUAL_EVALUATED")) == len(events)

    decisions = offline_validation.collect_decisions(events, "s1")
    journalled_cycles = {r.cycle_id for r in journal.read_all()}
    assert {d.cycle_id for d in decisions} == journalled_cycles, (
        "every decision the journal holds must reach the screen, including the ones "
        "whose rows were first written in an earlier event"
    )
    assert rows_in_first_event == 6, "3 decisions plus the 3 cycles that quoted their horizon"
    scored = [d for d in decisions if d.verdict not in {"PENDING", "GAP"}]
    assert {d.cycle_id for d in scored} == {"c0", "c1", "c2"}


def test_daemon_records_no_exploration_lesson(tmp_path):
    cfg = config(tmp_path, interval=0)
    journal = JsonlJournal(cfg.journal_path)
    reflection_memory = ReflectionMemory(tmp_path / "reflection.json")
    knowledge_library = KnowledgeLibrary(tmp_path / "knowledge")
    daemon = AgentDaemon(
        config=cfg,
        loop=FakeLoop(journal=journal, strategy_id="hold-strategy"),
        sleep=lambda seconds: None,
        journal=journal,
        reflection_memory=reflection_memory,
        strategy_library=StrategyLibrary(cfg.strategy_dir),
        curriculum_agent=StructuredCurriculumAgent(),
        knowledge_admission=KnowledgeAdmission(knowledge_library=knowledge_library),
        reflect_every=1,
    )

    _one_cycle_then_curriculum(daemon)

    assert knowledge_library.list(status="ACCEPTED", tags=("exploration",))
    assert journal.read_events("KNOWLEDGE_ARTIFACT_PROPOSED")
    reviewed = journal.read_events("KNOWLEDGE_ARTIFACT_ADMISSION_REVIEWED")[-1]
    assert reviewed.status == "ACCEPTED"


def test_daemon_persists_lifecycle_updates(tmp_path):
    cfg = config(tmp_path, interval=0)
    journal = JsonlJournal(cfg.journal_path)
    reflection_memory = ReflectionMemory(tmp_path / "reflection.json")
    strategy_library = StrategyLibrary(cfg.strategy_dir)
    strategy_library.save(
        StrategySpec(
            strategy_id="trial",
            name="Trial",
            kind="FIXED_SIZE",
            symbols=("SPY",),
            parameters={"action": "BUY", "quantity": 1, "confidence": 0.8},
            max_position_value=100,
            enabled=True,
            lifecycle="PROBATION",
            created_at=datetime.now(tz=timezone.utc),
            rationale="test",
        )
    )
    loop = FakeLoop(journal=journal, strategy_id="trial", action="BUY", quantity=1, status="SUBMITTED", confidence=0.8, strategy_spec=strategy_library.load("trial"))
    daemon = AgentDaemon(
        config=cfg,
        loop=loop,
        sleep=lambda seconds: None,
        journal=journal,
        reflection_memory=reflection_memory,
        strategy_library=strategy_library,
        lifecycle_manager=StrategyLifecycleManager(min_active_cycles=1, probation_cycles=1),
        reflect_every=1,
    )

    daemon.run(max_cycles=1)

    # Phase 6: the daemon is what supplies the evidence the gate needs, so this test
    # is the end-to-end proof that a promotion can actually happen. Without an
    # OFFLINE_VALIDATION_COMPLETED event on the journal the gate correctly refuses,
    # so one is written first - a daemon that could never promote anything would be a
    # freeze, not a gate.
    from datetime import datetime as _dt
    from datetime import timezone as _tz

    from autopoiesis.models import JournalEvent
    assert strategy_library.load("trial").lifecycle == "PROBATION", (
        "no offline evidence was journalled, so the gate must refuse"
    )
    journal.append_event(JournalEvent(
        event_id="cf-trial", event_type="OFFLINE_VALIDATION_COMPLETED",
        timestamp=_dt.now(tz=_tz.utc), status="SUCCESS",
        message="screened", strategy_id="trial",
        payload={"strategy_id": "trial", "verdict": "PASS_SCREENED",
                 "eligibility_version": 1,
                 "strategy_provenance": capture(strategy_library.load("trial")).model_dump(mode="json"),
                 "source_cycle_ids": ["cycle-1"],
                 "reason": "screened", "scored": 12, "good_holds": 9,
                 "good_hold_ratio": 0.75},
    ))
    daemon._manage_strategy_lifecycle()

    assert strategy_library.load("trial").lifecycle == "ACTIVE"
    event = journal.read_events("STRATEGY_LIFECYCLE_UPDATED")[-1]
    assert event.strategy_id == "trial"
    assert event.payload["old_lifecycle"] == "PROBATION"
    assert event.payload["new_lifecycle"] == "ACTIVE"


def _spec(strategy_id, lifecycle="PROBATION", action="BUY"):
    return StrategySpec(
        strategy_id=strategy_id,
        name=strategy_id,
        kind="FIXED_SIZE",
        symbols=("SPY",),
        parameters={"action": action, "quantity": 1, "confidence": 0.8},
        max_position_value=1000,
        lifecycle=lifecycle,
        created_at=datetime(2026, 6, 1, tzinfo=timezone.utc),
        rationale="test",
    )


def _cf_event(strategy_id, verdicts):
    from autopoiesis.models import JournalEvent
    return JournalEvent(
        event_id=f"cf-{strategy_id}-{len(verdicts)}",
        event_type="COUNTERFACTUAL_EVALUATED",
        timestamp=datetime(2026, 6, 2, tzinfo=timezone.utc),
        status="SUCCESS",
        payload={
            "rows": [
                {
                    "cycle_id": f"{strategy_id}-c{i}",
                    "strategy_id": strategy_id,
                    "action": "HOLD",
                    "verdict": verdict,
                    "net_return_pct": -1.0 if verdict == "GOOD_HOLD" else 1.0,
                }
                for i, verdict in enumerate(verdicts)
            ]
        },
    )


def test_a_rejected_strategy_is_retired_by_the_rule_set(tmp_path):
    """The veto now lives in `StrategyLifecycleManager`, not in the daemon.

    It used to be `AgentDaemon._apply_offline_rejection`, which meant the same screen
    verdict produced PAUSED here and RETIRED from `review()` - one piece of evidence, two
    rulings. These tests used to call that method directly, so they are rewritten onto the
    rule set that is now the single implementation. PAUSED became RETIRED deliberately:
    RETIRED is terminal in the rules and a strategy whose own recorded decisions were this
    bad has earned a final answer rather than another probation.
    """
    from datetime import datetime, timezone

    from autopoiesis import offline_validation
    from autopoiesis.strategy_engine import StrategyLifecycleManager, StrategyResult

    result = offline_validation.validate(
        [type("D", (), {"cycle_id": f"c{i}", "action": "BUY", "verdict": "FALSE_TRADE",
                        "net_return_pct": -1.0})() for i in range(12)],
        strategy_id="loser",
    )
    assert result.rejected

    decisions = StrategyLifecycleManager().review(
        [_spec("loser")],
        [StrategyResult(strategy_id="loser", cycles=40, submitted_orders=12,
                        rejected_orders=0, errors=0, score=0.0, trade_attempts=12,
                        evaluated_at=datetime.now(tz=timezone.utc))],
        {"loser": result},
    )

    assert [d.new_lifecycle for d in decisions] == ["RETIRED"]
    assert "FALSE" not in decisions[0].reason
    assert "scored" in decisions[0].reason, "the ruling must carry its evidence"


def test_offline_screening_never_promotes_a_strategy(tmp_path):
    """A strategy that screened well must still be waiting for live evidence."""
    from datetime import datetime, timezone

    from autopoiesis import offline_validation
    from autopoiesis.strategy_engine import StrategyLifecycleManager

    decisions_in = [
        type("D", (), {"cycle_id": f"c{i}", "action": "HOLD", "verdict": "GOOD_HOLD",
                       "net_return_pct": -1.0})()
        for i in range(6)
    ] + [
        # Scored trades as well as scored holds: a pass now needs both (MIN_TRADE_EVIDENCE).
        type("D", (), {"cycle_id": f"t{i}", "action": "BUY", "verdict": "GOOD_TRADE",
                       "net_return_pct": 1.0})()
        for i in range(6)
    ]
    result = offline_validation.validate(decisions_in, strategy_id="sound")
    assert result.verdict == offline_validation.PASS_SCREENED

    decisions = StrategyLifecycleManager().review(
        [_spec("sound", lifecycle="PROBATION")],
        [type("R", (), {"strategy_id": "sound", "cycles": 0, "cumulative_cycles": 0,
                        "submitted_orders": 0,
                        "rejected_orders": 0, "errors": 0, "score": 0.5,
                        "trade_attempts": 0, "pnl_evidence": "", "realized_pnl": None,
                        "strategy_fault_rejections": None, "subbed_orders": 0,
                        "evaluated_at": datetime.now(tz=timezone.utc)})()],
        {"sound": result},
    )

    assert not [d for d in decisions if d.new_lifecycle == "ACTIVE"], (
        "screening through must not promote; only prospective live cycles can"
    )


def test_a_first_cycle_candidate_is_never_touched(tmp_path):
    """A brand-new candidate has no history, so the screen returns INCONCLUSIVE and
    must leave it in PROBATION rather than reading silence as failure."""
    from datetime import datetime, timezone

    from autopoiesis import offline_validation
    from autopoiesis.strategy_engine import StrategyLifecycleManager, StrategyResult

    result = offline_validation.validate([], strategy_id="fresh")
    assert result.verdict == offline_validation.INCONCLUSIVE

    decisions = StrategyLifecycleManager().review(
        [_spec("fresh", lifecycle="PROBATION")],
        [type("R", (), {"strategy_id": "fresh", "cycles": 1, "cumulative_cycles": 1,
                        "submitted_orders": 0,
                        "rejected_orders": 0, "errors": 0, "score": 0.5,
                        "trade_attempts": 0, "pnl_evidence": "", "realized_pnl": None,
                        "strategy_fault_rejections": None,
                        "evaluated_at": datetime.now(tz=timezone.utc)})()],
        {"fresh": result},
    )

    assert not [d for d in decisions if d.new_lifecycle in {"PAUSED", "RETIRED"}]


def test_an_already_retired_strategy_is_not_resurrected_or_rewritten(tmp_path):
    from datetime import datetime, timezone

    from autopoiesis import offline_validation
    from autopoiesis.strategy_engine import StrategyLifecycleManager, StrategyResult

    result = offline_validation.validate(
        [type("D", (), {"cycle_id": f"c{i}", "action": "BUY", "verdict": "FALSE_TRADE",
                        "net_return_pct": -1.0})() for i in range(12)],
        strategy_id="dead",
    )
    assert result.rejected

    decisions = StrategyLifecycleManager().review(
        [_spec("dead", lifecycle="RETIRED")],
        [StrategyResult(strategy_id="dead", cycles=40, submitted_orders=12,
                        rejected_orders=0, errors=0, score=0.0, trade_attempts=12,
                        evaluated_at=datetime.now(tz=timezone.utc))],
        {"dead": result},
    )

    assert decisions == []


class MaintenanceExplodingLoop(FakeLoop):
    """A loop that trades fine while maintenance raises on every call.

    `_maintenance` and `_reset_daily_count_if_needed` had no exception boundary of their own,
    and neither do five of the functions `_maintenance` calls. Anything reaching them with a
    shape they do not expect - a journal record the evaluator cannot read, a strategy file
    that no longer parses - propagated out of `run()` and ended the process.
    """
    def __init__(self):
        super().__init__()
        self.maintenance_failures = 0

    def run_cycle(self, symbol, **_kwargs):
        self.symbols.append(symbol)
        return


def test_maintenance_failure_does_not_stop_trading(tmp_path, monkeypatch):
    cfg = config(tmp_path, symbols=("SPY",), interval=0)
    loop = MaintenanceExplodingLoop()
    daemon = AgentDaemon(config=cfg, loop=loop, sleep=lambda seconds: None)

    def exploding():
        loop.maintenance_failures += 1
        raise ValueError("a strategy file no longer parses")

    monkeypatch.setattr(daemon, "_maintenance", exploding)
    monkeypatch.setattr(daemon, "_reset_daily_count_if_needed", exploding)

    exit_code = daemon.run(max_cycles=2)

    # The daemon keeps trading through maintenance failures and still shuts down cleanly.
    assert exit_code == 0
    assert loop.symbols == ["SPY", "SPY"], (
        f"trading stopped when maintenance failed; symbols traded: {loop.symbols}"
    )
    assert loop.maintenance_failures >= 2

    heartbeat = HealthMonitor(cfg.heartbeat_path).read()
    assert heartbeat is not None
    assert heartbeat.error_count >= 2, "the failure must be counted, not swallowed silently"


def test_no_measurement_produces_no_claim_about_the_model(tmp_path):
    """A lesson must never assert something the system has not measured.

    This produces the calibration lesson, so the property that matters most is the
    negative one: with no scored decisions there is no calibration, and a system that
    invents a lesson about the model anyway is worse than one that says nothing. It
    would put a fabricated claim into every subsequent decision prompt.

    The positive case is not synthetic here - it needs enough real counterfactual
    verdicts for two buckets to clear `MIN_SCORED_DECISIONS`, which is what
    `doctor` reports on and what this reads.
    """
    from autopoiesis.knowledge_library import KnowledgeLibrary

    cfg = config(tmp_path, interval=0)
    journal = JsonlJournal(cfg.journal_path)
    knowledge_library = KnowledgeLibrary(cfg.knowledge_dir)

    daemon = AgentDaemon(
        config=cfg,
        loop=FakeLoop(journal=journal, strategy_id="hold-strategy"),
        sleep=lambda seconds: None,
        journal=journal,
        strategy_library=StrategyLibrary(cfg.strategy_dir),
        knowledge_admission=KnowledgeAdmission(knowledge_library=knowledge_library),
    )
    # One real cycle, so the journal is not empty. The point of this test is that
    # one unscored cycle still supports no claim.
    daemon.run(max_cycles=1)
    daemon._record_calibration_lesson()

    assert knowledge_library.list(status="ACCEPTED") == [], (
        "one unscored cycle cannot support a claim about the model's reliability"
    )
    assert journal.read_events("KNOWLEDGE_ARTIFACT_PROPOSED") == []
    assert journal.read_events("KNOWLEDGE_ARTIFACT_ADMISSION_REVIEWED") == []


def test_a_calibration_claim_is_published_only_with_records_to_attribute_it_to(
    tmp_path, monkeypatch
):
    """A lesson is a claim, and a claim needs something behind it.

    Two independent conditions both have to hold. The report must say
    MIS-CALIBRATED *and* at least two buckets must each clear
    `MIN_SCORED_DECISIONS`, because a single unlucky run produces a bad Brier score
    just as readily as a real pattern and publishing that to every decision prompt
    would be the system learning from noise. And there must be scored cycles to
    cite, which `KnowledgeArtifact` enforces by refusing an artifact with no source.

    Only the blocking half is asserted here. The publishing half needs enough real
    counterfactual verdicts to fill two buckets - thirty scored decisions each - which
    is what this project's own journal has and what a synthetic fixture would only
    imitate. `doctor`'s MIS-CALIBRATED warning and the lesson that mirrors it are the
    same computation, so a change that broke one would break both.
    """
    from autopoiesis import calibration
    from autopoiesis.knowledge_library import KnowledgeLibrary

    cfg = config(tmp_path, interval=0)
    journal = JsonlJournal(cfg.journal_path)
    knowledge_library = KnowledgeLibrary(cfg.knowledge_dir)
    daemon = AgentDaemon(
        config=cfg,
        loop=FakeLoop(journal=journal, strategy_id="hold-strategy"),
        sleep=lambda seconds: None,
        journal=journal,
        strategy_library=StrategyLibrary(cfg.strategy_dir),
        knowledge_admission=KnowledgeAdmission(knowledge_library=knowledge_library),
    )
    daemon.run(max_cycles=1)

    report = calibration.CalibrationReport(
        source="llm", total_decisions=200, scored=200, brier=0.9, base_rate=0.5,
        verdict="MIS-CALIBRATED: brier 0.9",
        buckets=(
            calibration.Bucket(low=0.6, high=0.8, n=200, correct=10),
            calibration.Bucket(low=0.0, high=0.2, n=40, correct=37),
        ),
    )
    monkeypatch.setattr(calibration, "calibrate", lambda rows, **kw: report)

    daemon._record_calibration_lesson()
    assert knowledge_library.list(status="ACCEPTED") == [], (
        "two well-populated buckets are still not enough while there are no scored "
        "cycles to cite - a claim with nothing behind it must not be published"
    )
    assert journal.read_events("KNOWLEDGE_ARTIFACT_PROPOSED") == []


def _calibration_daemon(tmp_path):
    """A daemon with the pieces `_record_calibration_lesson` needs, over one real cycle."""
    from autopoiesis.knowledge_library import KnowledgeLibrary

    cfg = config(tmp_path, interval=0)
    journal = JsonlJournal(cfg.journal_path)
    knowledge_library = KnowledgeLibrary(cfg.knowledge_dir)
    daemon = AgentDaemon(
        config=cfg,
        loop=FakeLoop(journal=journal, strategy_id="hold-strategy"),
        sleep=lambda seconds: None,
        journal=journal,
        strategy_library=StrategyLibrary(cfg.strategy_dir),
        knowledge_admission=KnowledgeAdmission(knowledge_library=knowledge_library),
    )
    daemon.run(max_cycles=1)
    return daemon, journal, knowledge_library


def test_a_day_effect_is_not_published_to_the_model_as_a_character_trait(tmp_path, monkeypatch):
    """The lesson this project was teaching was a description of the weather.

    For weeks every maintenance pass told the model its confidence "runs backwards",
    with a 0.0-0.2 bucket at 90.6% and a 0.6-0.8 bucket at 6%. Both numbers were the
    market's: correctness on this account is mostly the trading day's, and those buckets
    sat on different days. Read against their own days the margins are zero. Publishing
    that reading as a lesson puts a false claim into every subsequent decision prompt,
    so the lesson is gated on the day-adjusted margin being materially negative - and with
    it at zero, nothing is published.
    """
    from autopoiesis import calibration

    daemon, journal, knowledge_library = _calibration_daemon(tmp_path)
    monkeypatch.setattr(calibration, "calibrate", lambda rows, **kw: calibration.CalibrationReport(
        source="llm", total_decisions=200, scored=200, brier=0.40, day_brier=0.27, days=4,
        base_rate=0.53, verdict="MIS-CALIBRATED: brier 0.40",
        buckets=(
            calibration.Bucket(low=0.0, high=0.2, n=40, correct=36, day_expected_accuracy=0.90),
            calibration.Bucket(low=0.4, high=0.6, n=80, correct=60, day_expected_accuracy=0.60),
            calibration.Bucket(low=0.6, high=0.8, n=160, correct=10, day_expected_accuracy=0.06),
        ),
        top_bucket_day_margin=-0.001,
        worst_bucket_day_margin=-0.001,
    ))

    daemon._record_calibration_lesson()

    assert knowledge_library.list(status="ACCEPTED") == [], (
        "a raw inversion that its own days explain must not become a lesson"
    )
    assert journal.read_events("KNOWLEDGE_ARTIFACT_PROPOSED") == []


def test_the_lesson_that_is_published_quotes_the_day_adjusted_margin(tmp_path, monkeypatch):
    """When the finding survives the control, the model is told the controlled number.

    Otherwise the fix is only a deletion: the lesson would go quiet and the one stratum
    that genuinely underperforms - high-confidence trades, 19 points under their days on
    the live record - would stop reaching the model at all.
    """
    from autopoiesis import calibration, counterfactual

    daemon, journal, knowledge_library = _calibration_daemon(tmp_path)
    # The lesson cites scored cycles, and `build_rows` only keeps decisions whose
    # `decision_source` is the model - so the cycle has to be an LLM one. It is written by
    # hand rather than through `FakeLoop`, which does not set that field.
    llm_record = journal.read_all()[0].model_copy(update={
        "decision": TradeDecision(
            symbol="SPY", action="HOLD", quantity=0, confidence=0.6, rationale="r",
            strategy_id="hold-strategy", decision_source="llm",
            strategy_provenance=capture(synthetic_spec("hold-strategy")),
        ),
    })
    journal.append(llm_record)
    record_cycle_id = llm_record.cycle_id
    monkeypatch.setattr(
        counterfactual, "evaluate",
        lambda records, **kw: type(
            "R", (), {"rows": [type("Row", (), {"cycle_id": record_cycle_id,
                                                "verdict": calibration.FALSE_TRADE})()]}
        )(),
    )
    monkeypatch.setattr(calibration, "calibrate", lambda rows, **kw: calibration.CalibrationReport(
        source="llm", total_decisions=200, scored=200, brier=0.40, day_brier=0.27, days=4,
        base_rate=0.53, verdict="MIS-CALIBRATED: brier 0.40",
        buckets=(
            calibration.Bucket(low=0.6, high=0.8, n=160, correct=10, day_expected_accuracy=0.34),
            calibration.Bucket(low=0.4, high=0.6, n=40, correct=24, day_expected_accuracy=0.62),
        ),
        top_bucket_day_margin=-0.28,
        worst_bucket_day_margin=-0.28,
    ))

    daemon._record_calibration_lesson()

    accepted = knowledge_library.list(status="ACCEPTED")
    assert len(accepted) == 1, [a.artifact_id for a in accepted]
    answer = accepted[0].answer
    assert "days it was taken on were right 34%" in answer, answer
    # 10/160 = 6% against a 34% expectation. The margin is computed from the bucket rather
    # than copied from the report's field, so the sentence cannot state a number the
    # buckets do not support.
    assert "a margin of -28%" in answer, answer
    assert "0.130 of the gap is the market's direction" in answer, answer
    assert "runs backwards" not in answer, (
        "the claim that was measured to be a day effect must not come back"
    )


def test_one_maintenance_pass_screens_on_the_scores_it_just_recorded(tmp_path):
    """The screen ran on a read of the ledger taken before this pass recorded anything.

    So a decision scored in pass N reached its strategy's screen in pass N+1, fifteen
    minutes later, and the lifecycle saw that verdict a pass after that. The stages now hand
    their appended events forward: one pass, from a journal with no counterfactuals at all,
    must produce a screen that has scored every decision.
    """
    daemon, journal = _screening_daemon(tmp_path)
    for i in range(3):
        decision, quote = _scored_cycle(f"c{i}", price=100.0 + i, horizon_price=101.0 + i)
        journal.append(decision)
        journal.append(quote)
    assert not journal.read_events("COUNTERFACTUAL_EVALUATED")

    daemon._maintenance()

    assert journal.read_events("COUNTERFACTUAL_EVALUATED"), "the pass recorded the ledger"
    screen = _screen_payloads(journal).get("s1", {})
    graded = screen.get("scored", 0) + screen.get("neutral", 0)
    assert graded == 3, f"and screened on all three in the same pass, got {screen}"


# --- PAUSED is re-examined, but only on evidence and only with room ----------


def _paused_setup(tmp_path, *, paused_days_ago=5, backlog=0, margin=0.05, verdict="PASS_SCREENED",
                  record_pause=True, rules_would_repause=False):
    from datetime import timedelta
    from types import SimpleNamespace
    from uuid import uuid4

    from autopoiesis.models import JournalEvent
    from autopoiesis.offline_validation import OfflineValidationResult
    from autopoiesis.strategy_engine import StrategyLifecycleDecision

    now = datetime.now(tz=timezone.utc)
    cfg = config(tmp_path, interval=0)
    journal = JsonlJournal(cfg.journal_path)
    library = StrategyLibrary(cfg.strategy_dir)
    spec = StrategySpec(
        strategy_id="p1", name="p1", kind="FIXED_SIZE", symbols=("SPY",),
        parameters={"action": "BUY", "quantity": 1, "confidence": 0.7}, max_position_value=1000,
        enabled=True, lifecycle="PAUSED", created_at=now, rationale="test",
    )
    library.save(spec)
    if record_pause:
        journal.append_event(JournalEvent(
            event_id=str(uuid4()), event_type="STRATEGY_LIFECYCLE_UPDATED",
            timestamp=now - timedelta(days=paused_days_ago), status="SUCCESS", message="m",
            strategy_id="p1", payload={"phase": "applied", "new_lifecycle": "PAUSED"},
        ))

    class _Rules:
        def review(self, strategies, results, evidence):
            if rules_would_repause:
                return [StrategyLifecycleDecision(strategies[0], "PAUSED", "no exploration")]
            return []

    admission = SimpleNamespace(
        probation_backlog=lambda results: backlog, max_probation_queue=13,
        probation_selector=SimpleNamespace(min_probation_cycles=13),
    )
    daemon = AgentDaemon(
        config=cfg, loop=FakeLoop(journal=journal), sleep=lambda s: None, journal=journal,
        strategy_library=library, lifecycle_manager=_Rules(), strategy_admission=admission,
        now=lambda: now,
    )
    screen = OfflineValidationResult(strategy_id="p1", verdict=verdict, reason="r", scored=12,
                                     day_margin=margin)
    return daemon, {"p1": screen}


def test_a_paused_strategy_with_evidence_and_room_returns_to_probation(tmp_path):
    daemon, evidence = _paused_setup(tmp_path)
    (decision,) = daemon._reconsider_paused([], evidence)
    assert decision.new_lifecycle == "PROBATION"
    assert decision.update["probation_restarts"] == 1
    assert "margin +0.050" in decision.reason


def test_a_full_queue_reopens_nothing(tmp_path):
    daemon, evidence = _paused_setup(tmp_path, backlog=13)
    assert daemon._reconsider_paused([], evidence) == []


def test_a_recent_pause_is_not_reopened(tmp_path):
    daemon, evidence = _paused_setup(tmp_path, paused_days_ago=1)
    assert daemon._reconsider_paused([], evidence) == []


def test_a_pause_time_not_on_the_record_is_not_invented(tmp_path):
    daemon, evidence = _paused_setup(tmp_path, record_pause=False)
    assert daemon._reconsider_paused([], evidence) == []


def test_a_raw_gate_pass_is_not_enough(tmp_path):
    daemon, evidence = _paused_setup(tmp_path, margin=None)
    assert daemon._reconsider_paused([], evidence) == []


def test_a_strategy_the_rules_would_pause_again_is_left_paused(tmp_path):
    """Reopen-then-repause is churn: STATUS.md measured it lengthening the queue for nothing."""
    daemon, evidence = _paused_setup(tmp_path, rules_would_repause=True)
    assert daemon._reconsider_paused([], evidence) == []


# --- an unreadable broker clock is not a reason to stop trading ------------------------------
#
# Measured 2026-10-08, twice in one day: `alpaca_trade_api` raised `ConnectTimeout` on
# `GET /v2/clock` after a network stall, the exception propagated out of `run()`, and systemd's
# `StartLimitBurst=5` then refused to restart. A transient network problem ended the session with one
# traceback in `daemon.out` and nothing in the journal.


class _ClockFails:
    def __init__(self, open_now: bool = True, fail_times: int = 99):
        self.open_now, self.fail_times, self.calls = open_now, fail_times, 0

    def should_trade_now(self) -> bool:
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ConnectionError("timed out connecting to paper-api.alpaca.markets")
        return self.open_now


def _daemon_with_clock(tmp_path, clock, *, sleeps: list[int], statuses: list[tuple[str, str]], **kwargs):
    daemon = AgentDaemon.__new__(AgentDaemon)
    for name, value in (
        ("config", config(tmp_path, interval=1)),
        ("scheduler", clock),
        ("sleep", lambda seconds: sleeps.append(seconds)),
        ("_heartbeat", lambda status, message: statuses.append((status, message))),
        ("_append_event", lambda *a, **k: None),
        ("error_count", 0),
        ("_clock_failures", 0),
        ("cycle_count", 0),
        ("daily_cycle_count", 0),
        ("current_cycle_date", None),
        ("_stop_requested", False),
        ("_appended", []),
    ):
        setattr(daemon, name, value)
    return daemon


def test_an_unreadable_clock_backs_off_and_says_so_instead_of_propagating(tmp_path):
    """The regression, directly: the call that raised killed the process."""
    sleeps: list[int] = []
    statuses: list[tuple[str, str]] = []
    clock = _ClockFails(fail_times=99)
    daemon = _daemon_with_clock(tmp_path, clock, sleeps=sleeps, statuses=statuses)

    assert daemon._should_trade_now() is False
    assert daemon.error_count == 1
    assert daemon._clock_failures == 1
    assert sleeps and sleeps[0] == 15, "a backoff must actually wait, not just record"
    assert statuses[-1][0] == "BACKING_OFF"
    assert "clock unreadable" in statuses[-1][1]


def test_the_backoff_grows_with_consecutive_failures_and_resets_on_the_first_success(tmp_path):
    """A broker that is down must not be hammered by a tight retry loop, and a single stall must
    cost one skipped round rather than every round after it."""
    sleeps: list[int] = []
    statuses: list[tuple[str, str]] = []
    clock = _ClockFails(fail_times=3)
    daemon = _daemon_with_clock(tmp_path, clock, sleeps=sleeps, statuses=statuses)

    assert [daemon._should_trade_now() for _ in range(3)] == [False, False, False]
    assert sleeps == [15, 30, 45], "consecutive failures back off further each time"
    assert daemon._should_trade_now() is True, "a recovered clock trades again"
    assert daemon._clock_failures == 0, "and the backoff resets, so one stall is not permanent"
    assert daemon.error_count == 3, "every failure is still counted"


def test_a_closed_market_is_not_counted_as_a_broker_failure(tmp_path):
    """Reading "closed" is a successful read. Conflating the two would make an after-hours daemon
    look permanently broken and eventually back off to five-minute sleeps after the open."""
    sleeps: list[int] = []
    statuses: list[tuple[str, str]] = []
    clock = _ClockFails(open_now=False, fail_times=0)
    daemon = _daemon_with_clock(tmp_path, clock, sleeps=sleeps, statuses=statuses)

    assert daemon._should_trade_now() is False
    assert daemon.error_count == 0
    assert sleeps == [], "a closed market is not a backoff case"


def _paused_after_restarts(tmp_path, restarts: int):
    """The live PAUSED setup, with a strategy that has already been reopened `restarts` times."""
    from datetime import timedelta
    from types import SimpleNamespace
    from uuid import uuid4

    from autopoiesis.models import JournalEvent
    from autopoiesis.offline_validation import OfflineValidationResult

    now = datetime.now(tz=timezone.utc)
    cfg = config(tmp_path, interval=0)
    journal = JsonlJournal(cfg.journal_path)
    library = StrategyLibrary(cfg.strategy_dir)
    spec = StrategySpec(
        strategy_id="p1", name="p1", kind="FIXED_SIZE", symbols=("SPY",),
        parameters={"action": "BUY", "quantity": 1, "confidence": 0.7}, max_position_value=1000,
        enabled=True, lifecycle="PAUSED", created_at=now, rationale="test",
        probation_restarts=restarts,
    )
    library.save(spec)
    journal.append_event(JournalEvent(
        event_id=str(uuid4()), event_type="STRATEGY_LIFECYCLE_UPDATED",
        timestamp=now - timedelta(days=5), status="SUCCESS", message="m",
        strategy_id="p1", payload={"phase": "applied", "new_lifecycle": "PAUSED"},
    ))

    class _Rules:
        def review(self, strategies, results, evidence):
            return []

    admission = SimpleNamespace(
        probation_backlog=lambda results: 0, max_probation_queue=13,
        probation_selector=SimpleNamespace(min_probation_cycles=13),
    )
    daemon = AgentDaemon(
        config=cfg, loop=FakeLoop(journal=journal), sleep=lambda s: None, journal=journal,
        strategy_library=library, lifecycle_manager=_Rules(), strategy_admission=admission,
        now=lambda: now,
    )
    screen = OfflineValidationResult(strategy_id="p1", verdict="PASS_SCREENED", reason="r",
                                     scored=12, day_margin=0.05)
    return daemon, {"p1": screen}


def test_a_paused_strategy_is_not_reopened_forever(tmp_path):
    """The reopen loop, bounded. This is what actually held the queue shut.

    The guard in `_reconsider_paused` asks the lifecycle rules whether they "would immediately
    pause or retire it again". For a candidate paused because it produced no exploration
    evidence the answer is always no verdict at all: it is not served again, so its reflection
    window is empty and `_review_one` returns None on `result.cycles <= 0`. Absence of a
    ruling was read as permission, and the strategy was reopened every `PAUSED_REVIEW_DAYS`
    forever - `probation_restarts` climbing past 300, which the selector then scaled the
    probation budget by, so each reopen made the queue harder to drain than the last.

    Measured on the live library 2026-10-12: `trend-follow-buy-010` had been reopened 319
    times, ran 151 selected cycles that session without submitting an order, and its probation
    slot blocked the admission gate for the whole session.
    """
    from autopoiesis.strategy_engine import MAX_PROBATION_RESTARTS

    # Inside the bound it is reopened, and the counter advances by one rather than by a
    # function of lifetime service.
    for restarts in range(MAX_PROBATION_RESTARTS):
        daemon, evidence = _paused_after_restarts(tmp_path / f"r{restarts}", restarts)
        (decision,) = daemon._reconsider_paused([], evidence)
        assert decision.new_lifecycle == "PROBATION", f"restart {restarts} is inside the bound"
        assert decision.update == {"probation_restarts": restarts + 1}, (
            "the counter must count re-openings; it was `served // budget + 1`, which reached "
            "319 on a strategy that had been reopened 319 times but grew without limit for any "
            "strategy with a long service record"
        )

    # Past the bound it is left alone, even with room in the queue and evidence on its side.
    daemon, evidence = _paused_after_restarts(tmp_path / "spent", 319)
    assert daemon._reconsider_paused([], evidence) == [], (
        "a strategy that has been reopened MAX_PROBATION_RESTARTS times and is still unable to "
        "produce an outcome must stop occupying a probation slot"
    )


def test_a_counted_error_leaves_its_cause_in_the_heartbeat(tmp_path):
    """2026-10-24: `error_count` read 1 and nothing recorded which of four sources it was."""
    cfg = config(tmp_path)
    daemon = AgentDaemon(config=cfg, loop=FakeLoop())
    assert daemon.health.read() is None
    daemon._heartbeat("RUNNING", "start")
    assert daemon.health.read().last_error is None

    daemon._count_error("broker clock", TimeoutError("connect timed out"))
    daemon._heartbeat("BACKING_OFF", "later message that overwrites the status")

    beat = daemon.health.read()
    assert beat.error_count == 1
    assert "broker clock: TimeoutError: connect timed out" in beat.last_error
    daemon._heartbeat("RUNNING", "recovered")
    assert "broker clock" in daemon.health.read().last_error, "the cause outlives the message"


def test_scoring_covers_a_symbol_only_a_strategy_serves(tmp_path, monkeypatch):
    """A strategy on a symbol outside config.symbols produced decisions no pass ever scored, so it
    could never leave probation. The scoring set is configured + served + held."""
    daemon, _journal = _screening_daemon(tmp_path)
    daemon.strategy_library.save(
        StrategySpec(
            strategy_id="qqq-served", name="q", kind="FIXED_SIZE", symbols=("QQQ",),
            parameters={"action": "BUY", "quantity": 1, "confidence": 0.7},
            max_position_value=1000, enabled=True, lifecycle="PROBATION",
            created_at=datetime.now(tz=timezone.utc), rationale="test",
        )
    )
    daemon.strategy_library.save(
        StrategySpec(
            strategy_id="msft-paused", name="m", kind="FIXED_SIZE", symbols=("MSFT",),
            parameters={"action": "BUY", "quantity": 1, "confidence": 0.7},
            max_position_value=1000, enabled=True, lifecycle="PAUSED",
            created_at=datetime.now(tz=timezone.utc), rationale="test",
        )
    )
    seen = {}
    from autopoiesis import counterfactual as cf

    real = cf.evaluate_symbols

    def spy(records, *, symbols, **kwargs):
        seen["symbols"] = list(symbols)
        return real(records, symbols=symbols, **kwargs)

    monkeypatch.setattr(cf, "evaluate_symbols", spy)
    daemon._record_counterfactuals(_events=[])

    assert "QQQ" in seen["symbols"], "a served, unconfigured symbol must be scored"
    assert "MSFT" not in seen["symbols"], "a paused strategy serves nothing"
    assert set(daemon.config.symbols) <= set(seen["symbols"])
    assert len(seen["symbols"]) == len(set(seen["symbols"]))


def _probe_spec(strategy_id, *, action="BUY", lifecycle=None):
    from autopoiesis.models import StrategySpec

    spec = StrategySpec(
        strategy_id=strategy_id, name=strategy_id, kind="FIXED_SIZE", symbols=("SPY",),
        parameters={"action": action, "quantity": 1, "confidence": 0.7},
        max_position_value=100, created_at=datetime.now(tz=timezone.utc), rationale="test",
    )
    return spec if lifecycle is None else spec.model_copy(update={"lifecycle": lifecycle})


def test_a_clashing_live_id_is_renamed_and_a_retired_one_is_left_for_readmission(tmp_path):
    """2026-11-07..09: 51 of 60 admission rejections were "strategy_id already exists"; the model is
    never shown the ids, so it cannot avoid them. The daemon makes the id unique instead."""
    daemon, _, _, library = make_daemon_with_learning(tmp_path)
    library.save(_probe_spec("probe", lifecycle="PROBATION"))
    library.save(_probe_spec("probe-v2", lifecycle="ACTIVE"))
    library.save(_probe_spec("old", lifecycle="RETIRED"))

    renamed, original = daemon._unique_strategy_spec(_probe_spec("probe"))
    assert (renamed.strategy_id, original) == ("probe-v3", "probe")
    same, none = daemon._unique_strategy_spec(_probe_spec("old"))
    assert (same.strategy_id, none) == ("old", None), "a retired id is the re-admission path"
    fresh, none = daemon._unique_strategy_spec(_probe_spec("brand-new"))
    assert (fresh.strategy_id, none) == ("brand-new", None)


def test_a_renamed_duplicate_is_still_refused_for_its_behaviour_and_the_heartbeat_moves_between_calls(tmp_path):
    from autopoiesis.models import CurriculumTask

    calls = []

    class SameIdCurriculum:
        """SYNTHETIC: always proposes the id that already exists, with the same behaviour."""

        def propose(self, **kwargs):
            calls.append("propose")
            return CurriculumTask(
                task_id=f"t{len(calls)}", task_type="STRATEGY_SPEC", summary="same id again",
                strategy_spec=_probe_spec("probe"), rationale="test",
            )

    daemon, journal, _, library = make_daemon_with_learning(tmp_path, curriculum_agent=SameIdCurriculum())
    library.save(_probe_spec("hold-baseline", lifecycle="BASELINE").model_copy(update={"kind": "HOLD_BASELINE", "parameters": {}}))
    library.save(_probe_spec("probe", lifecycle="PROBATION"))
    real_heartbeat = daemon._heartbeat

    def heartbeat(status, message):
        calls.append(f"heartbeat:{message}")
        return real_heartbeat(status, message)

    daemon._heartbeat = heartbeat
    daemon.run(max_cycles=1)

    reviews = [e for e in journal.read_events() if e.event_type == "STRATEGY_ADMISSION_REVIEWED"]
    assert reviews, "the proposal must reach admission"
    first = reviews[0]
    assert first.payload["renamed_from"] == "probe" and first.strategy_id.startswith("probe-v")
    assert "already exists" not in first.message and "behaviourally identical" in first.message
    i = calls.index("propose")
    assert "heartbeat:maintenance: curriculum proposal reviewed" in calls[i + 1:], calls
    # A duplicate is not retried. (A run may hold more than one maintenance pass, so count the
    # retries on the record, not the calls.)
    assert not any(e.payload.get("retry") for e in reviews), [e.message for e in reviews]
    assert len(reviews) == calls.count("propose"), "one review per proposal, no second call for a duplicate"
    proposed = next(e for e in journal.read_events() if e.event_type == "CURRICULUM_PROPOSED")
    assert proposed.payload["strategy_spec"]["strategy_id"] == "probe", "the proposed spec is journalled whole"


def test_a_non_duplicate_rejection_is_still_retried_after_a_heartbeat(tmp_path):
    from autopoiesis.models import CurriculumTask, StrategySpec

    calls = []

    class OffMandate:
        """SYNTHETIC: proposes a symbol outside the allowlist, then a valid one."""

        def propose(self, **kwargs):
            calls.append("propose")
            symbol = "TSLA" if len(calls) == 1 else "SPY"
            return CurriculumTask(
                task_id=f"t{len(calls)}", task_type="STRATEGY_SPEC", summary="x",
                strategy_spec=StrategySpec(
                    strategy_id=f"fixed-{symbol.lower()}", name="x", kind="FIXED_SIZE", symbols=(symbol,),
                    parameters={"action": "BUY", "quantity": 1, "confidence": 0.7}, max_position_value=100,
                    created_at=datetime.now(tz=timezone.utc), rationale="t",
                ),
                rationale="t",
            )

    daemon, _journal, _, library = make_daemon_with_learning(tmp_path, curriculum_agent=OffMandate())
    library.save(_probe_spec("hold-baseline", lifecycle="BASELINE").model_copy(update={"kind": "HOLD_BASELINE", "parameters": {}}))
    real_heartbeat = daemon._heartbeat
    daemon._heartbeat = lambda status, message: (calls.append(f"heartbeat:{message}"), real_heartbeat(status, message))[1]
    _one_cycle_then_curriculum(daemon)

    assert calls.count("propose") >= 2, calls
    first, second = [i for i, c in enumerate(calls) if c == "propose"][:2]
    assert "heartbeat:maintenance: curriculum proposal reviewed" in calls[first + 1:second], calls


def test_curriculum_capped_rule_family_does_not_trigger_outer_retry(tmp_path):
    """Live 2026-12-09: already-capped RULE families ('already has N live members') skip duplicate outer retry."""
    calls: list[str] = []

    class CappedRuleProposer:
        def propose(self, **kwargs):
            calls.append("propose")
            return CurriculumTask(
                task_id=f"t{len(calls)}",
                task_type="STRATEGY_SPEC",
                summary="spy vol_adj_return",
                strategy_spec=StrategySpec(
                    strategy_id=f"rule-spy-vol-adj-return-{len(calls) + 2:03d}",
                    name="SPY Vol Adj",
                    kind="RULE",
                    symbols=("SPY",),
                    parameters={
                        "signal": "vol_adj_return",
                        "lookback": 55,
                        "threshold_pct": 1.0,
                        "when_above": "BUY",
                        "when_below": "HOLD",
                        "quantity": 1,
                        "confidence": 0.6,
                    },
                    max_position_value=100,
                    created_at=datetime.now(tz=timezone.utc),
                    rationale="t",
                ),
                rationale="t",
            )

    daemon, journal, _, library = make_daemon_with_learning(tmp_path, curriculum_agent=CappedRuleProposer())
    library.save(_probe_spec("hold-baseline", lifecycle="BASELINE").model_copy(update={"kind": "HOLD_BASELINE", "parameters": {}}))
    for idx in (1, 2):
        library.save(
            StrategySpec(
                strategy_id=f"rule-spy-vol-adj-return-existing-{idx:03d}",
                name=f"SPY Existing {idx}",
                kind="RULE",
                symbols=("SPY",),
                parameters={
                    "signal": "vol_adj_return",
                    "lookback": 40 + idx * 10,
                    "threshold_pct": 1.0,
                    "when_above": "BUY",
                    "when_below": "HOLD",
                    "quantity": 1,
                    "confidence": 0.6,
                },
                max_position_value=100,
                enabled=True,
                lifecycle="PAUSED",
                created_at=datetime.now(tz=timezone.utc),
                rationale="existing",
            )
        )
    daemon.run(max_cycles=1)

    reviews = [e for e in journal.read_events() if e.event_type == "STRATEGY_ADMISSION_REVIEWED"]
    assert len(reviews) == 1
    assert calls == ["propose"]
    assert reviews[0].status == "REJECTED"
    assert "already has" in reviews[0].message
    assert not any(e.payload.get("retry") for e in reviews)


def _no_exploration_daemon(tmp_path, *, strategy_id):
    cfg = config(tmp_path, interval=0)
    journal = JsonlJournal(cfg.journal_path)
    knowledge_library = KnowledgeLibrary(tmp_path / "knowledge")
    daemon = AgentDaemon(
        config=cfg, loop=FakeLoop(journal=journal, strategy_id=strategy_id),
        sleep=lambda seconds: None, journal=journal,
        knowledge_admission=KnowledgeAdmission(knowledge_library=knowledge_library),
    )
    return daemon, journal, knowledge_library


def _held_round(cycle_id, symbol):
    """SYNTHETIC: a HOLD round for a held symbol that no strategy decided (no provenance)."""
    return FakeLoop().run_once(symbol).model_copy(update={"cycle_id": cycle_id})


def test_a_no_exploration_lesson_cites_only_cycles_a_strategy_decided(tmp_path):
    """Live 2026-11-10: held BIL/TLT rounds in the window rejected 17 of 17 lessons."""
    daemon, journal, library = _no_exploration_daemon(tmp_path, strategy_id="hold-strategy")
    daemon.loop.run_once("SPY")
    journal.append(_held_round("held-tlt", "TLT"))
    library.verify_journal_sources(journal.read_all())

    summary = daemon._recent_exploration_summary()
    assert summary["no_exploration"] and "held-tlt" in summary["cycle_ids"]
    daemon._record_no_exploration_lesson(summary)

    proposed = journal.read_events("KNOWLEDGE_ARTIFACT_PROPOSED")[-1]
    assert proposed.payload["source_refs"] == ["cycle-1"]
    assert journal.read_events("KNOWLEDGE_ARTIFACT_ADMISSION_REVIEWED")[-1].status == "ACCEPTED"


def test_a_window_with_no_strategy_decision_proposes_no_lesson(tmp_path):
    daemon, journal, library = _no_exploration_daemon(tmp_path, strategy_id=None)
    journal.append(_held_round("held-tlt", "TLT"))
    library.verify_journal_sources(journal.read_all())
    summary = daemon._recent_exploration_summary()
    assert summary["no_exploration"]
    daemon._record_no_exploration_lesson(summary)
    assert journal.read_events("KNOWLEDGE_ARTIFACT_PROPOSED") == []


def test_identical_no_exploration_lesson_is_not_reproposed_as_duplicate(tmp_path):
    daemon, journal, library = _no_exploration_daemon(tmp_path, strategy_id="hold-strategy")
    daemon.loop.run_once("SPY")
    library.verify_journal_sources(journal.read_all())
    summary = daemon._recent_exploration_summary()

    daemon._record_no_exploration_lesson(summary)
    daemon._record_no_exploration_lesson(summary)

    assert len(journal.read_events("KNOWLEDGE_ARTIFACT_PROPOSED")) == 1
    assert len(journal.read_events("KNOWLEDGE_ARTIFACT_ADMISSION_REVIEWED")) == 1


def test_unservable_probation_strategy_is_paused_and_never_reopened(tmp_path):
    """Strategies on a symbol owned by CoreSleeve leave PROBATION with a journalled transition."""
    from autopoiesis.guardian import Guardian
    from autopoiesis.offline_validation import OfflineValidationResult
    from autopoiesis.strategy_admission import StrategyAdmission

    cfg = config(tmp_path, interval=0)
    journal = JsonlJournal(cfg.journal_path)
    library = StrategyLibrary(cfg.strategy_dir)
    guardian = Guardian(allowlist={"SPY", "XLB"}, max_position_value=1000, max_daily_loss=500)
    admission = StrategyAdmission(
        guardian=guardian, strategy_library=library, core_sleeve_symbol="SPY",
    )
    spy_rule = StrategySpec(
        strategy_id="rule-spy-zombie", name="SPY Zombie", kind="RULE", symbols=("SPY",),
        parameters={"signal": "return_over_n", "lookback": 50, "threshold_pct": 0.5,
                    "when_above": "BUY", "when_below": "SELL", "quantity": 1, "confidence": 0.6},
        max_position_value=500, lifecycle="PROBATION",
        created_at=datetime(2026, 11, 1, tzinfo=timezone.utc), rationale="test",
    )
    library.save(spy_rule)
    daemon = AgentDaemon(
        config=cfg, loop=FakeLoop(journal=journal), sleep=lambda s: None, journal=journal,
        strategy_library=library, strategy_admission=admission,
        lifecycle_manager=StrategyLifecycleManager(min_active_cycles=1, probation_cycles=1),
        reflection_memory=ReflectionMemory(tmp_path / "reflection.json"),
        reflect_every=1,
    )
    daemon.run(max_cycles=1)
    daemon._manage_strategy_lifecycle()
    assert library.load("rule-spy-zombie").lifecycle == "PAUSED"
    assert admission.probation_backlog() == 0
    assert journal.read_events("STRATEGY_LIFECYCLE_UPDATED")[-1].payload["new_lifecycle"] == "PAUSED"
    assert daemon._reconsider_paused([], {"rule-spy-zombie": OfflineValidationResult(
        strategy_id="rule-spy-zombie", verdict="PASS_SCREENED", reason="ok", scored=12, day_margin=0.05,
    )}) == []


class _CountingCurriculum:
    """SYNTHETIC: counts model calls; proposes a fresh baseline each time."""

    def __init__(self):
        self.calls = 0

    def propose(self, **kwargs):
        self.calls += 1
        return CurriculumTask(
            task_id=f"t{self.calls}", task_type="STRATEGY_SPEC", summary="x",
            strategy_spec=_probe_spec(f"fresh-{self.calls}"), rationale="test",
        )


def test_no_model_call_while_the_probation_queue_is_full(tmp_path):
    """Live 2026-11-10 11:41Z: a full curriculum call ended in the capacity refusal."""
    curriculum = _CountingCurriculum()
    daemon, journal, _, _ = make_daemon_with_learning(tmp_path, curriculum_agent=curriculum)
    daemon.strategy_admission.max_probation_queue = 0  # SYNTHETIC: the cap is already reached
    daemon.run(max_cycles=1)
    assert curriculum.calls == 0
    skipped = [e for e in journal.read_events() if e.event_type == "CURRICULUM_SKIPPED"]
    assert skipped and "cap" in skipped[0].message
    assert not [e for e in journal.read_events() if e.event_type == "CURRICULUM_PROPOSED"]


def test_the_curriculum_is_called_while_there_is_room(tmp_path):
    curriculum = _CountingCurriculum()
    daemon, journal, _, _ = make_daemon_with_learning(tmp_path, curriculum_agent=curriculum)
    _one_cycle_then_curriculum(daemon)
    assert curriculum.calls >= 1
    assert not [e for e in journal.read_events() if e.event_type == "CURRICULUM_SKIPPED"]


class _OpeningScheduler:
    """Synthetic clock: market closed, the next open `until_open` seconds away."""

    def __init__(self, until_open: int):
        self.until_open = until_open

    def should_trade_now(self):
        return False

    def seconds_until_next_open(self, default: int) -> int:
        return self.until_open


def _maintenance_stage_calls(tmp_path, monkeypatch, scheduler) -> list[str]:
    cfg = config(tmp_path)
    daemon = AgentDaemon(config=cfg, loop=FakeLoop(), scheduler=scheduler,
                         reflection_memory=ReflectionMemory(tmp_path / "reflection.json"),
                         curriculum_agent=CapturingCurriculum())
    daemon.journal = None
    calls: list[str] = []
    monkeypatch.setattr(daemon, "_resolve_unresolved_submissions", lambda: 0)
    monkeypatch.setattr(daemon, "_resolve_pending_fills", lambda: 0)
    monkeypatch.setattr(daemon, "_latest_evidence_batch", lambda: None)
    monkeypatch.setattr(daemon, "_ingest_broker_evidence", lambda: None)
    monkeypatch.setattr(daemon, "_reflect", lambda **kwargs: calls.append("reflection"))
    monkeypatch.setattr(daemon, "_curriculum_proposal", lambda: calls.append("curriculum"))
    monkeypatch.setattr(daemon, "_manage_strategy_lifecycle", lambda **kwargs: calls.append("lifecycle"))
    daemon._maintenance()
    return calls


def test_reflection_and_curriculum_wait_when_the_open_is_near(tmp_path, monkeypatch):
    """Measured 2026-11-10: a pass that began at 09:28 NY ran reflection (6 min) and two curriculum
    model calls (8 min each), and the first round of the day ran at 09:51. Inside the lead window
    the two slow stages wait; the rest of the pass still runs."""
    calls = _maintenance_stage_calls(tmp_path, monkeypatch, _OpeningScheduler(until_open=600))
    assert calls == ["lifecycle"]


def test_reflection_and_curriculum_run_when_the_open_is_far(tmp_path, monkeypatch):
    calls = _maintenance_stage_calls(tmp_path, monkeypatch, _OpeningScheduler(until_open=5 * 3600))
    assert calls == ["reflection", "curriculum", "lifecycle"]


def test_slow_stages_wait_when_the_open_passes_during_the_pass(tmp_path, monkeypatch):
    """Measured 2026-11-25: a pass that began before the open reached the check after it, when the
    next open was already tomorrow's, ran reflection and curriculum, and the first cycle landed at
    09:50. The first round of the day is still owed, so the slow stages wait."""

    class _OpensMidPass(_OpeningScheduler):
        asked = 0

        def should_trade_now(self):
            self.asked += 1
            return self.asked > 1

    calls = _maintenance_stage_calls(tmp_path, monkeypatch, _OpensMidPass(until_open=23 * 3600))
    assert calls == ["lifecycle"]


def test_a_scheduler_without_next_open_keeps_the_old_order(tmp_path, monkeypatch):
    calls = _maintenance_stage_calls(tmp_path, monkeypatch, FakeScheduler(False))
    assert calls == ["reflection", "curriculum", "lifecycle"]


def test_an_unreadable_clock_keeps_the_old_order(tmp_path, monkeypatch):
    from autopoiesis.scheduler import MarketScheduler

    def unreadable():
        raise ConnectionError("synthetic: broker clock unreachable")

    calls = _maintenance_stage_calls(tmp_path, monkeypatch, MarketScheduler(clock_provider=unreadable))
    assert calls == ["reflection", "curriculum", "lifecycle"]


def test_a_real_clock_near_the_open_defers_the_slow_stages(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from autopoiesis.scheduler import MarketScheduler

    soon = datetime.now(tz=timezone.utc) + timedelta(minutes=2)
    clock = SimpleNamespace(is_open=False, next_open=soon.isoformat(), next_close=None)
    calls = _maintenance_stage_calls(tmp_path, monkeypatch, MarketScheduler(clock_provider=lambda: clock))
    assert calls == ["lifecycle"]


def test_screen_intervened_probation_buy_counts_as_exploration_attempt(tmp_path):
    """Regression for 2026-12-02: 59 probation strategies were paused at cycle 13.

    When the offline screen converts a strategy's BUY to HOLD, `loop.py` records the
    final HOLD on `record.decision` and preserves the intended BUY on
    `record.intervention.original_action`. `evaluator.py` counted `original_action`,
    but `_cumulative_cycles_by_strategy` only checked `record.decision.action` and
    overrode `cumulative_trade_attempts` to 0 - triggering a false pause before the
    strategy could reach the 24h counterfactual horizon.
    """
    from autopoiesis.models import DecisionIntervention

    cfg = config(tmp_path, symbols=("XLB",), interval=0)
    journal = JsonlJournal(cfg.journal_path)
    library = StrategyLibrary(cfg.strategy_dir)
    spec = StrategySpec(
        strategy_id="rule-xlb-probe-001",
        name="XLB Probe",
        kind="RULE",
        symbols=("XLB",),
        parameters={
            "signal": "z_score",
            "lookback": 55,
            "threshold_pct": 1.0,
            "when_above": "BUY",
            "when_below": "HOLD",
            "quantity": 1,
            "confidence": 0.6,
        },
        max_position_value=5000.0,
        enabled=True,
        lifecycle="PROBATION",
        created_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
        rationale="regression test",
    )
    library.save(spec)
    prov = capture(spec)
    snap = AccountSnapshot(
        equity=100_000, cash=100_000, buying_power=100_000, portfolio_value=100_000, daily_loss=0
    )
    for i in range(13):
        journal.append(CycleRecord(
            cycle_id=f"c-intervened-{i}",
            snapshot=DataSnapshot(
                symbol="XLB",
                timestamp=datetime(2026, 12, 2, 15, i, tzinfo=timezone.utc),
                market_open=True,
                last_price=50.0,
                source="alpaca",
                account=snap,
            ),
            decision=TradeDecision(
                symbol="XLB",
                action="HOLD",
                quantity=0,
                confidence=0.6,
                rationale="selection_unavailable: screen gate hold",
                hold_reason="other",
                strategy_id=spec.strategy_id,
                strategy_provenance=prov,
            ),
            intervention=DecisionIntervention(
                reason="selection_unavailable: this strategy has not passed the screen",
                original_action="BUY",
                original_quantity=1,
                original_confidence=0.6,
                original_rationale="rule triggered BUY",
            ),
            guardian=GuardianResult(approved=True, reason="approved"),
            execution=ExecutionResult(status="SKIPPED", order_id=None, filled_quantity=0, message="hold"),
            strategy_id=spec.strategy_id,
        ))

    daemon = AgentDaemon(
        config=cfg,
        loop=FakeLoop(journal=journal),
        sleep=lambda s: None,
        journal=journal,
        strategy_library=library,
        reflection_memory=ReflectionMemory(tmp_path / "reflection.json"),
        lifecycle_manager=StrategyLifecycleManager(min_active_cycles=5, probation_cycles=13),
        reflect_every=1,
    )
    cycles, attempts = daemon._cumulative_cycles_by_strategy()
    assert cycles[spec.strategy_id] == 13
    assert attempts[spec.strategy_id] == 13

    daemon._reflect()
    daemon._manage_strategy_lifecycle()
    updated = library.load(spec.strategy_id)
    assert updated.lifecycle == "PROBATION"
    assert updated.lifecycle_reason != "probation produced no exploration evidence"


def test_recent_rejections_keeps_re_rejected_strategy_at_newest_tail(tmp_path):
    """Re-rejecting an older strategy_id must move it to the newest tail of _recent_rejections."""
    from datetime import datetime, timezone

    from autopoiesis.journal import JsonlJournal
    from autopoiesis.models import JournalEvent

    journal = JsonlJournal(tmp_path / "journal.jsonl")
    events = [
        ("s-repeat", "repeated cap reason"),
        ("s-1", "r1"),
        ("s-2", "r2"),
        ("s-3", "r3"),
        ("s-4", "r4"),
        ("s-5", "r5"),
        ("s-6", "r6"),
        ("s-repeat", "repeated cap reason again"),
    ]
    for idx, (sid, reason) in enumerate(events):
        journal.append_event(
            JournalEvent(
                event_id=f"ev-rej-{idx}",
                event_type="STRATEGY_ADMISSION_REVIEWED",
                status="REJECTED",
                message=reason,
                strategy_id=sid,
                payload={"accepted": False, "reason": reason},
                timestamp=datetime(2026, 12, 3, 12, idx, tzinfo=timezone.utc),
            )
        )

    daemon = AgentDaemon.__new__(AgentDaemon)
    daemon.journal = journal
    recent = daemon._recent_rejections(limit=6)
    ids = [item["strategy_id"] for item in recent]
    assert ids[-1] == "s-repeat"
    assert len(ids) == 6
    assert recent[-1]["rejected_because"] == "repeated cap reason again"


def test_apply_lifecycle_decision_skips_redundant_probation_restart_when_reason_unchanged(tmp_path):
    """Closed-market maintenance passes must not inflate probation_restarts when nothing advanced."""
    from datetime import datetime, timezone

    from autopoiesis.journal import JsonlJournal
    from autopoiesis.strategy_engine import StrategyLibrary, StrategyLifecycleDecision

    now = datetime(2026, 12, 4, 4, 0, tzinfo=timezone.utc)
    journal = JsonlJournal(tmp_path / "journal.jsonl")
    library = StrategyLibrary(tmp_path / "strategies")
    reason_53 = (
        "served its full 53-cycle probation budget without submitting an order and only 0 "
        "scored decision(s), below the 10 needed to judge it; returns to probation to be served again"
    )
    spec = StrategySpec(
        strategy_id="rule-qqq-var55", name="QQQ", kind="RULE", symbols=("QQQ",),
        parameters={"signal": "vol_adj_return", "lookback": 55, "threshold_pct": 1.0,
                    "when_above": "BUY", "when_below": "SELL", "quantity": 1, "confidence": 0.6},
        max_position_value=5000.0, enabled=True, lifecycle="PROBATION",
        lifecycle_reason=reason_53, probation_restarts=1, created_at=now, rationale="t",
    )
    library.save(spec)

    daemon = AgentDaemon.__new__(AgentDaemon)
    daemon.journal = journal
    daemon.strategy_library = library
    daemon.last_cycle_id = None
    daemon._appended = []
    daemon.now = lambda: now

    # Unchanged cycle+scored count: no-op (no events, restarts stays 1).
    daemon._apply_lifecycle_decision(
        StrategyLifecycleDecision(spec, "PROBATION", reason_53, update={"probation_restarts": 2})
    )
    assert journal.read_events("STRATEGY_LIFECYCLE_UPDATED") == []
    assert library.load(spec.strategy_id).probation_restarts == 1

    # Advanced cycle count changes reason: updates once to restarts=2 and records lifecycle events.
    reason_54 = reason_53.replace("53-cycle", "54-cycle")
    daemon._apply_lifecycle_decision(
        StrategyLifecycleDecision(spec, "PROBATION", reason_54, update={"probation_restarts": 2})
    )
    assert library.load(spec.strategy_id).probation_restarts == 2
    assert len(journal.read_events("STRATEGY_LIFECYCLE_UPDATED")) == 2


def test_apply_lifecycle_decision_skips_mid_grant_and_post_ceiling_restarts(tmp_path):
    """Intraday cycles inside a grant or past the 52-cycle ceiling must not inflate restarts."""
    from datetime import datetime, timezone

    from autopoiesis.guardian import Guardian
    from autopoiesis.journal import JsonlJournal
    from autopoiesis.models import StrategyResult
    from autopoiesis.strategy_admission import StrategyAdmission
    from autopoiesis.strategy_engine import StrategyLibrary, StrategyLifecycleDecision

    now = datetime(2026, 12, 4, 15, 30, tzinfo=timezone.utc)
    journal = JsonlJournal(tmp_path / "journal.jsonl")
    library = StrategyLibrary(tmp_path / "strategies")
    spec = StrategySpec(
        strategy_id="rule-xlb-sma55-buyhold-001", name="XLB SMA", kind="RULE", symbols=("XLB",),
        parameters={"signal": "price_vs_sma", "lookback": 55, "threshold_pct": 1.2,
                    "when_above": "BUY", "when_below": "HOLD", "quantity": 1, "confidence": 0.6},
        max_position_value=5000.0, enabled=True, lifecycle="PROBATION",
        probation_restarts=0, created_at=now, rationale="t",
    )
    library.save(spec)

    daemon = AgentDaemon.__new__(AgentDaemon)
    daemon.journal = journal
    daemon.strategy_library = library
    daemon.strategy_admission = StrategyAdmission(
        guardian=Guardian(allowlist={"XLB"}, max_position_value=5000, max_daily_loss=500),
        strategy_library=library,
    )
    daemon.last_cycle_id = None
    daemon._appended = []
    daemon.now = lambda: now

    def _result(cycles: int) -> StrategyResult:
        return StrategyResult(
            strategy_id=spec.strategy_id,
            cycles=cycles,
            cumulative_cycles=cycles,
            submitted_orders=0,
            rejected_orders=0,
            errors=0,
            score=0.0,
            trade_attempts=1,
            cumulative_trade_attempts=1,
            evaluated_at=now,
        )

    def _reason(cycles: int) -> str:
        return (
            f"served its full {cycles}-cycle probation budget without submitting an order and "
            "only 0 scored decision(s), below the 10 needed to judge it; returns to probation to be served again"
        )

    # Cycle 39 (restarts=0 -> 1) extends grant from 39 to ceiling 52: applied once.
    daemon._apply_lifecycle_decision(
        StrategyLifecycleDecision(spec, "PROBATION", _reason(39), update={"probation_restarts": 1}),
        result=_result(39),
    )
    loaded = library.load(spec.strategy_id)
    assert loaded.probation_restarts == 1
    assert len(journal.read_events("STRATEGY_LIFECYCLE_UPDATED")) == 2

    # Cycles 40..51 are still inside the active 52-cycle grant: zero extra writes/events.
    for cycle in (40, 45, 51):
        daemon._apply_lifecycle_decision(
            StrategyLifecycleDecision(loaded, "PROBATION", _reason(cycle), update={"probation_restarts": 2}),
            result=_result(cycle),
        )
    assert library.load(spec.strategy_id).probation_restarts == 1
    assert len(journal.read_events("STRATEGY_LIFECYCLE_UPDATED")) == 2

    # Cycle 52+ already exhausted the ceiling; bumping restarts buys zero cycles and is skipped.
    for cycle in (52, 53):
        daemon._apply_lifecycle_decision(
            StrategyLifecycleDecision(loaded, "PROBATION", _reason(cycle), update={"probation_restarts": 2}),
            result=_result(cycle),
        )
    assert library.load(spec.strategy_id).probation_restarts == 1
    assert len(journal.read_events("STRATEGY_LIFECYCLE_UPDATED")) == 2


def test_a_screen_pass_reads_the_scored_rows_once_however_many_strategies_there_are(tmp_path, monkeypatch):
    """On 2026-12-22 the pass took about 12 minutes, inside market hours, because each of 247
    strategies walked every journalled row again."""
    from autopoiesis import offline_validation

    daemon, journal = _screening_daemon(tmp_path)
    _losing_cycles(journal, ["c1", "c2", "c3"])
    daemon._record_counterfactuals(_events=[])
    spec = daemon.strategy_library.list()[0]
    for i in range(20):
        daemon.strategy_library.save(spec.model_copy(update={"strategy_id": f"extra-{i}"}))
    walked = 0
    real = offline_validation.coerce.field_dict_tuple

    def counting(value, where):
        nonlocal walked
        rows = real(value, where)
        walked += len(rows)
        return rows

    monkeypatch.setattr(offline_validation.coerce, "field_dict_tuple", counting)
    events = journal.read_events("COUNTERFACTUAL_EVALUATED")
    total = sum(len(e.payload["rows"]) for e in events)
    daemon._screen_all_strategies(_events=events)
    assert walked <= 4 * total, f"{walked} rows walked for {total} journalled"
