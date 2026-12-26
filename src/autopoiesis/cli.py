from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import requests

from autopoiesis.basket import BasketSleeve
from autopoiesis.bills import BillSleeve
from autopoiesis.broker_evidence import BrokerEvidenceProvider, latest_evidence_batch
from autopoiesis.config import AgentConfig, ollama_think_value
from autopoiesis.curriculum import StructuredCurriculumAgent, generate_curriculum_task_json
from autopoiesis.daemon import AgentDaemon
from autopoiesis.data_gateway import AlpacaDataGateway
from autopoiesis.evaluator import (
    OWNER_FILLS_KEY,
    PNL_EVIDENCE_MISSING,
    DeterministicEvaluator,
    compact_report_payload,
    confirmed_fill_activities,
    owner_fill_activities,
)
from autopoiesis.executor import AlpacaPaperExecutor
from autopoiesis.fill_reconciler import FillReconciler
from autopoiesis.guardian import Guardian
from autopoiesis.health import HealthMonitor
from autopoiesis.information import InformationProvider
from autopoiesis.journal import JsonlJournal
from autopoiesis.knowledge_admission import KnowledgeAdmission
from autopoiesis.knowledge_library import KnowledgeLibrary
from autopoiesis.llm_decision import (
    ATTENTION_NUM_CTX,
    CURRICULUM_NUM_CTX,
    CURRICULUM_TIMEOUT_S,
    HybridDecisionEngine,
    OllamaDecisionEngine,
)
from autopoiesis.loop import TradingLoop
from autopoiesis.models import BrokerEvidenceBatch, InstrumentProfile, JournalEvent, JournalEventStatus
from autopoiesis.order_reconciler import OrderReconciler
from autopoiesis.policy_engine import PolicyEngine
from autopoiesis.reflection_memory import ReflectionMemory
from autopoiesis.risk_judgment import RiskJudgment
from autopoiesis.scheduler import MarketScheduler
from autopoiesis.shadow import ShadowExecutor, ShadowShorts
from autopoiesis.sleeve import SLEEVE_STRATEGY_ID, CoreSleeve
from autopoiesis.strategy_admission import (
    CASH_EQUIVALENT_SYMBOLS,
    StrategyAdmission,
    admissible_strategy_symbols,
)
from autopoiesis.strategy_engine import StrategyLibrary, StrategyLifecycleManager
from autopoiesis.trade_counter import TradeCounter


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the minimum Alpaca paper-trading agent.")
    parser.add_argument("--check-env", action="store_true", help="Check external dependencies without trading.")
    parser.add_argument(
        "--once", action="store_true",
        help="Run the paper daemon for at most one cycle; exit without a cycle when the scheduler is closed.",
    )
    parser.add_argument("--daemon", action="store_true", help="Run the 24x7 paper-trading daemon.")
    parser.add_argument("--status", action="store_true", help="Print daemon heartbeat status.")
    parser.add_argument("--stop", action="store_true", help="Send SIGTERM to the daemon pidfile process.")
    parser.add_argument("--reconcile", action="store_true", help="Compare recent journal orders with Alpaca open orders.")
    parser.add_argument(
        "--attest-archive-baseline", action="store_true",
        help="Record an audited baseline for existing local journal history (offline; explicit operator evidence required).",
    )
    parser.add_argument("--ingest-evidence", action="store_true", help="Fetch broker paper evidence for the recent window.")
    parser.add_argument(
        "--ingest-owner-history", action="store_true",
        help="Journal the account owner's fills of allowlisted symbols from the full fill history (read-only).",
    )
    parser.add_argument("--evidence-report", action="store_true", help="Report broker-backed PnL evidence from journal and latest ingest.")
    parser.add_argument("--verify-profit-target", action="store_true", help="Report the configured daily paper-profit target in percentage points; UNKNOWN until agent allocation and aligned equity are available.")
    parser.add_argument("--version-summary", action="store_true", help="Print the code+config+model+prompt+schema version digest.")
    parser.add_argument("--max-cycles", type=int, default=None, help="Optional controlled daemon cycle limit for smoke tests.")
    parser.add_argument("--doctor", action="store_true", help="Check the whole system and exit non-zero on any fault.")
    parser.add_argument(
        "--watchdog", action="store_true",
        help="Run the recovery check: start the daemon if it is not running, and report why.",
    )
    parser.add_argument("--skip-broker", action="store_true", help="With --doctor, do not contact the broker.")
    parser.add_argument("--quiet", action="store_true", help="With --doctor, one compact line for logging.")
    args = parser.parse_args(argv)

    config = AgentConfig.from_env()
    if args.attest_archive_baseline:
        operator_id = os.environ.get("AUTOPOIESIS_OPERATOR_ID", "").strip()
        evidence_reference = os.environ.get("AUTOPOIESIS_EVIDENCE_REFERENCE", "").strip()
        reason = os.environ.get("AUTOPOIESIS_ATTESTATION_REASON", "").strip()
        if not all((operator_id, evidence_reference, reason)):
            parser.error(
                "--attest-archive-baseline requires AUTOPOIESIS_OPERATOR_ID, "
                "AUTOPOIESIS_EVIDENCE_REFERENCE, and AUTOPOIESIS_ATTESTATION_REASON"
            )
        try:
            JsonlJournal(config.journal_path, strict=True, lock_timeout=60.0).attest_archive_baseline(
                operator_id=operator_id,
                evidence_reference=evidence_reference,
                reason=reason,
            )
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"archive baseline attestation refused: {exc}")
            return 1
        print("archive baseline attested; history is trusted only from this recorded baseline forward")
        return 0
    if args.doctor:
        return _doctor(config, skip_broker=args.skip_broker, quiet=args.quiet)
    if args.check_env:
        return _check_env(config)
    if args.once:
        return _run_once(config)
    if args.daemon:
        return _run_daemon(config, max_cycles=args.max_cycles)
    if args.status:
        monitor = HealthMonitor(config.heartbeat_path, stale_after_seconds=config.stale_after_seconds)
        print(monitor.status_json())
        return 0 if monitor.is_live() else 1
    if args.stop:
        return _stop_daemon(config)
    if args.reconcile:
        return _reconcile(config)
    if args.ingest_evidence:
        return _ingest_evidence(config)
    if args.ingest_owner_history:
        return _ingest_owner_history(config)
    if args.evidence_report:
        return _evidence_report(config)
    if args.verify_profit_target:
        return _verify_profit_target(config)
    if args.version_summary:
        from autopoiesis.versioning import version_summary

        print(json.dumps(version_summary(config), indent=2, sort_keys=True))
        return 0
    if args.watchdog:
        return _watchdog(config)

    parser.print_help()
    return 2


SERVICE_NAME = "autopoiesis.service"


#: How long the watchdog waits for `systemctl restart`, which returns only after the old process has
#: stopped. The unit lets it finish a model call first (`TimeoutStopSec`, `tools/shutdown_budget.py`),
#: so a 60 s wait reported "could not restart" on restarts that then succeeded.
RESTART_WAIT_S = CURRICULUM_TIMEOUT_S + 90


def _watchdog(config: AgentConfig) -> int:
    """Recover an inactive or wedged daemon without disturbing healthy work.

    The watchdog unit ran `--doctor` every ten minutes and wrote the result to a log, which
    made it a reporter and nothing more. Combined with `StartLimitBurst=5` in the daemon's
    unit, that meant five crashes inside fifteen minutes left the daemon permanently stopped:
    systemd had given up and the only thing still running was the thing that noticed.

    So the unit's ExecStart is this instead. `reset-failed` clears the start-limit state
    systemd latched after the burst, then `start` retries. An active unit is checked against
    its heartbeat; a present stale/dead heartbeat gets one `restart` attempt.

    Deliberately conservative about the two ways this could do harm:
      * a fresh heartbeat is left alone, and a missing heartbeat or STOPPING state is unknown;
      * it makes at most one restart attempt per run, so recovery cannot loop tightly;
      * a start that immediately fails is recorded as a failure rather than retried in a
        tight loop, and the next attempt is ten minutes away, which is the timer's period.

    Exit 0 whether or not a recovery was needed - the timer's job is to have acted, not to
    signal. A non-zero exit here would make the unit look failed while having succeeded.
    """
    import subprocess

    def systemctl(*words: str) -> tuple[int | None, str]:
        command = ["systemctl", "--user", *words]
        try:
            proc = subprocess.run(
                command, capture_output=True, text=True, timeout=60 if words[0] != "restart" else RESTART_WAIT_S,
            )
        except subprocess.TimeoutExpired as exc:
            operation = " ".join(words)
            return None, f"systemctl {operation} timed out after {exc.timeout} seconds"
        return proc.returncode, (proc.stdout + proc.stderr).strip()

    active_rc, active_out = systemctl("is-active", SERVICE_NAME)
    if active_rc is None:
        print(f"watchdog: could not determine {SERVICE_NAME} state: {active_out}")
        return 0
    active_state = active_out.strip().lower()
    if active_rc == 0 and active_state == "active":
        monitor = HealthMonitor(
            config.heartbeat_path,
            stale_after_seconds=config.stale_after_seconds,
        )
        heartbeat = monitor.read()
        if heartbeat is None:
            print(f"watchdog: {SERVICE_NAME} is active; heartbeat missing or invalid, state unknown")
            return 0
        if heartbeat.status == "STOPPING":
            print(f"watchdog: {SERVICE_NAME} is active; orderly shutdown in progress")
            return 0
        if monitor.is_live():
            print(f"watchdog: {SERVICE_NAME} is active; heartbeat is live, nothing to do")
            return 0

        # is_live() reads the file again. Take one final snapshot after that check so a
        # concurrent shutdown or fresh heartbeat is observed before a state-changing call.
        latest = monitor.read()
        if latest is None:
            print(f"watchdog: {SERVICE_NAME} is active; heartbeat disappeared or became invalid, state unknown")
            return 0
        if latest.status == "STOPPING":
            print(f"watchdog: {SERVICE_NAME} is active; orderly shutdown is in progress")
            return 0
        if latest != heartbeat and monitor.is_live():
            print(f"watchdog: {SERVICE_NAME} is active; heartbeat became live, nothing to do")
            return 0

        restart_rc, restart_out = systemctl("restart", SERVICE_NAME)
        if restart_rc != 0:
            print(
                f"watchdog: could not restart {SERVICE_NAME} for stale/dead heartbeat: "
                f"{restart_out or f'exit status {restart_rc}'}"
            )
            return 0
        verify_rc, verify_out = systemctl("is-active", SERVICE_NAME)
        if verify_rc != 0 or verify_out.strip() != "active":
            print(
                f"watchdog: restart of {SERVICE_NAME} returned success but unit is "
                f"{verify_out!r}"
            )
            return 0
        print(f"watchdog: restarted {SERVICE_NAME} after stale/dead heartbeat")
        return 0

    # Only explicit stopped states are safe to recover. In-progress, unknown, and
    # query-error results leave the unit untouched because its current state is uncertain.
    if active_rc == 0 or active_state not in {"inactive", "failed"}:
        detail = active_out.strip() or f"exit status {active_rc}"
        print(f"watchdog: cannot safely recover {SERVICE_NAME}; is-active returned {detail!r}")
        return 0

    # `failed` means systemd may have latched a start limit; `inactive` means it is stopped.
    # reset-failed clears the limit before the single start attempt.
    reset_rc, reset_out = systemctl("reset-failed", SERVICE_NAME)
    if reset_rc != 0:
        detail = reset_out.strip() or f"exit status {reset_rc}"
        print(f"watchdog: systemctl reset-failed failed for {SERVICE_NAME}: {detail}")
        return 0
    start_rc, start_out = systemctl("start", SERVICE_NAME)
    if start_rc != 0:
        print(f"watchdog: could not start {SERVICE_NAME}: {start_out}")
        return 0

    print(f"watchdog: {SERVICE_NAME} was not running ({active_out or 'unknown'}) and has been started")
    verify_rc, verify_out = systemctl("is-active", SERVICE_NAME)
    if verify_rc != 0 or verify_out.strip() != "active":
        print(f"watchdog: start returned success but the unit is {verify_out!r}; it will fail again")
    return 0


def _doctor(config: AgentConfig, *, skip_broker: bool = False, quiet: bool = False) -> int:
    from autopoiesis.doctor import build_client, record, run_doctor

    report = run_doctor(config, client=build_client(config), skip_broker=skip_broker)
    record(report, config)
    if quiet:
        failures = ",".join(c.name for c in report.failures) or "none"
        warnings = ",".join(c.name for c in report.warnings) or "none"
        print(
            f"ok={not report.failures} exit={report.exit_code} "
            f"failures=[{failures}] warnings=[{warnings}] "
            f"checks={len(report.checks)}"
        )
    else:
        print(report.render())
        print()
        print(json.dumps(report.to_dict(), indent=2, sort_keys=True))
    return report.exit_code


def _check_env(config: AgentConfig) -> int:
    result = {
        "mode": config.mode,
        "model": config.model,
        "gpu_devices": config.gpu_devices,
        "alpaca_base_url": config.alpaca_base_url,
        "missing_alpaca_credentials": config.missing_alpaca_credentials(),
        "ollama_tags_accessible": False,
        "ollama_model_present": False,
        "requested_gpus_visible": _requested_gpus_visible(config.gpu_devices),
    }

    try:
        response = requests.get(f"{config.ollama_base_url}/api/tags", timeout=5)
        response.raise_for_status()
        tags = response.json().get("models", [])
        names = {item.get("name") for item in tags}
        result["ollama_tags_accessible"] = True
        result["ollama_model_present"] = config.model in names
    except Exception as exc:
        result["ollama_error"] = str(exc)

    print(json.dumps(result, indent=2, sort_keys=True))
    if result["missing_alpaca_credentials"] or not result["ollama_tags_accessible"] or not result["ollama_model_present"]:
        return 1
    return 0


def _execution_sink(config, client, journal):
    """The one place the execution sink is chosen.

    Shadow trading swaps the final call to the broker and nothing else, so the data,
    the model, the Guardian and the journal above it are the same ones that will
    trade for real. A shadow mode with its own decision path would be grading a
    different system and could pass while the real path failed.

    Anchored on a real function: an earlier attempt to insert this used
    `def _build_loop(` as its anchor, which does not exist in this file, so the two
    call sites were rewritten and the definition never landed. The startup test
    caught it as an unbound name before it could run.
    """
    if config.shadow:
        return ShadowExecutor(journal=journal)
    real = AlpacaPaperExecutor(client=client, base_url=config.alpaca_base_url, journal=journal)
    if config.shorts == "shadow":
        # Shorts are watched before they trade: SHORT and COVER become journalled intents,
        # every other order still reaches the paper broker.
        return ShadowShorts(real=real, shadow=ShadowExecutor(journal=journal))
    return real


def _run_once(config: AgentConfig) -> int:
    return _run_daemon(config, max_cycles=1)


def _run_daemon(config: AgentConfig, *, max_cycles: int | None = None) -> int:
    missing = config.missing_alpaca_credentials()
    if missing:
        print(json.dumps({"error": "missing Alpaca credentials", "missing": missing}, sort_keys=True))
        return 1

    if not config.is_paper_endpoint():
        print(json.dumps({"error": "Alpaca base URL must be paper trading"}, sort_keys=True))
        return 1

    try:
        from autopoiesis.broker_client import create_alpaca_client
    except ImportError as exc:
        print(json.dumps({"error": "alpaca-trade-api is not installed", "detail": str(exc)}, sort_keys=True))
        return 1

    client = create_alpaca_client(
        key_id=config.alpaca_api_key or "",
        secret_key=config.alpaca_secret_key or "",
        base_url=config.alpaca_base_url,
    )
    daemon = _build_agent_daemon(config, client)
    return daemon.run(max_cycles=max_cycles)


def _build_agent_daemon(
    config: AgentConfig, client, *, journal: JsonlJournal | None = None,
) -> AgentDaemon:
    """Assemble the production pipeline without running or reconciling it."""
    if journal is not None and journal.path.resolve() != config.journal_path.resolve():
        raise ValueError("supplied journal path does not match agent configuration")
    journal = journal if journal is not None else JsonlJournal(config.journal_path, strict=True, lock_timeout=60.0)
    strategy_library = StrategyLibrary(config.strategy_dir)
    knowledge_library = KnowledgeLibrary(config.knowledge_dir)
    reflection_memory = ReflectionMemory(config.journal_path.parent / "reflection.json")
    data_gateway = AlpacaDataGateway(client=client)
    guardian = Guardian(
        allowlist=config.allowlist,
        max_position_value=config.max_position_value,
        max_daily_loss=config.max_daily_loss,
        max_trades_per_day=config.max_trades_per_day,
        max_total_exposure=config.max_total_exposure,
        min_confidence=config.min_confidence,
        max_account_value=config.max_account_value or None,
        max_snapshot_age_seconds=config.stale_after_seconds,
        shorts=config.shorts,
        universe=config.universe,
        tradable=data_gateway.tradable_symbols if config.universe == "tradable" else None,
        min_price=config.min_price,
        hold_only=config.hold_only_symbols,
        sleeve_strategy_id=SLEEVE_STRATEGY_ID,
        bills=frozenset(config.bill_symbols),
        max_non_bill_exposure=config.max_non_bill_exposure or None,
    )
    # Declared before the daemon so the provider can read the daemon's own cycle count. The
    # incumbent cadence is defined over cycles, and the only cycle count the selector could
    # otherwise see is the one in reflection.json - a snapshot rewritten every 30 minutes, so
    # a cadence measured against it advances once per window and fires in whole-window
    # batches. Measured live on 2026-10-05: 0 incumbent selections in 8 cycles.
    served_count: dict[str, int] = {"cycles": 0}

    # ~300 cycles per symbol: the journal interleaves every symbol the daemon trades, and the
    # market context needs about three trading days of each.
    history_records = 300 * max(1, len(config.symbols))
    policy_engine = PolicyEngine(
        strategy_library=strategy_library,
        reflection_memory=reflection_memory,
        knowledge_library=knowledge_library,
        served_provider=lambda: served_count["cycles"],
        market_history=lambda: journal.last_n(history_records),
    )
    # The LLM proposes; the policy engine is the disclosed fallback. Guardian
    # reviews whatever comes out either way. Previously the daemon injected
    # policy_engine alone, so OllamaDecisionEngine.decide was unreachable
    # outside --once: every trade decision was a static JSON lookup.
    agent_lots = _agent_open_lots(journal)

    def cost_basis() -> dict[str, dict[str, object]]:
        # Frozen at start-up: the lots can only change through a fill, and a fill
        # does not happen inside a decision.
        #
        # Takes no symbol and returns every symbol's lots, because that is the
        # contract `HybridDecisionEngine` declares. It used to take a symbol and
        # return one symbol's lots, so the engine's zero-argument call raised
        # TypeError, the surrounding `except Exception` turned it into an empty
        # mapping, and the model was silently given no cost basis at all - the one
        # thing it needs to tell profit from loss.
        return {symbol: dict(lots) for symbol, lots in agent_lots.items() if lots}

    def _instrument_block(profile: InstrumentProfile) -> dict[str, object]:
        """The profile as the decision context carries it: the broker's own name first, then only
        the measurements that were actually made, with `None` fields absent rather than defaulted
        into a claim the broker never supported."""
        block: dict[str, object] = {"symbol": profile.symbol, "name": profile.name}
        for field in (
            "asset_class", "exchange", "status", "tradable", "marginable", "shortable",
            "easy_to_borrow", "fractionable", "last_price", "annualized_vol_pct",
            "avg_dollar_volume", "bars_used", "beta_spy", "corr_spy", "vol_ratio_spy",
            "corr_qqq", "corr_tlt", "corr_gld",
        ):
            value = getattr(profile, field)
            if value is not None:
                block[field] = value
        if profile.flags:
            block["flags"] = list(profile.flags)
        return block

    risk_judgment = RiskJudgment(data_gateway.daily_closes)
    decision_engine = HybridDecisionEngine(
        llm=OllamaDecisionEngine(
            base_url=config.ollama_base_url,
            model=config.model,
            gpu_devices=config.gpu_devices,
            timeout=config.llm_timeout_seconds,
            think=ollama_think_value(config.llm_think),
        ),
        policy_engine=policy_engine,
        lessons=policy_engine.relevant_lessons,
        risk_limits={
            "max_position_value": config.max_position_value,
            "max_daily_loss": config.max_daily_loss,
            "max_trades_per_day": config.max_trades_per_day,
            "max_total_exposure": config.max_total_exposure or None,
            "max_non_bill_exposure": config.max_non_bill_exposure or None,
            "bills": list(config.bill_symbols),
            "min_confidence": config.min_confidence,
            "allowlist": sorted(config.allowlist),
            "max_account_value": config.max_account_value or None,
            "shorts": config.shorts,
            "manage_account": config.whole_account,
            "universe": config.universe,
        },
        cost_basis=cost_basis,
        # Guardian's ceiling, so the uncovered path does not pay for a decision that will
        # be refused. Same number, one source.
        stale_after_seconds=config.stale_after_seconds,
        risk_provider=risk_judgment.block,
        # What the symbol is, and what is published about it. Both are context: neither is a
        # signal, and the instruction says so.
        instrument_provider=lambda symbol: (
            None
            if (profile := data_gateway.instrument_profile(symbol)) is None
            else _instrument_block(profile)
        ),
        news_provider=lambda symbol: data_gateway.recent_news(symbol, limit=3),
        information_provider=InformationProvider(config.journal_path.parent / "information").block,
        # ~300 five-minute cycles is a little over three trading days: enough for a 1-day
        # return and the regime's 78-bar window after repeated quotes are collapsed.
        market_history=lambda: journal.last_n(history_records),
        adjudication_mode=config.llm_adjudication,
        hold_only_symbols=sorted(config.hold_only_symbols),
    )
    loop = TradingLoop(
        data_gateway=data_gateway,
        decision_engine=decision_engine,
        guardian=guardian,
        executor=_execution_sink(config, client, journal),
        journal=journal,
        mode=config.mode,
        trade_counter=TradeCounter(journal=journal),
        manage_account=config.whole_account,
    )
    if config.sleeve_enabled:
        loop.sleeve = CoreSleeve(
            symbol=config.sleeve_symbol, pool=config.sleeve_pool,
            target_vol_pct=config.sleeve_target_vol_pct, risk_block=risk_judgment.block,
        )
    if config.basket_enabled:
        loop.basket = BasketSleeve(
            pool=config.basket_pool, targets_dir=config.basket_targets_dir,
            strategy_id=config.basket_strategy_id,
            excluded=(set(config.hold_only_symbols) | set(CASH_EQUIVALENT_SYMBOLS)
                      | ({config.sleeve_symbol} if config.sleeve_enabled else set())),
        )
    if config.bill_symbols:
        loop.bills = BillSleeve(
            symbols=config.bill_symbols, reserve=config.bill_reserve,
            max_position_value=config.max_position_value, max_total_exposure=config.max_total_exposure,
        )
    daemon = AgentDaemon(
        config=config,
        loop=loop,
        journal=journal,
        strategy_library=strategy_library,
        reflection_memory=reflection_memory,
        # The live per-cycle count, read through the cell above so the policy engine and
        # the selector measure the incumbent cadence against cycles rather than against a
        # 30-minute-old reflection snapshot.
        on_cycle_count=lambda n: served_count.__setitem__("cycles", n),
        curriculum_agent=(
            StructuredCurriculumAgent(
                transport=_ollama_curriculum_transport(config, should_stop=lambda: daemon._stop_requested),
                state_path=config.journal_path.parent / "curriculum_state.json",
                research_ledger=config.journal_path.parent / "signal_trials.jsonl",
                refused_kinds=config.refused_kinds,
            )
            if config.curriculum_enabled
            else None
        ),
        attention_transport=(
            _ollama_attention_transport(config, should_stop=lambda: daemon._stop_requested)
            if config.universe == "tradable" and config.attention_slots > 0
            else None
        ),
        strategy_admission=StrategyAdmission(
            guardian=guardian, strategy_library=strategy_library, refused_kinds=config.refused_kinds,
            signal_ledger=config.journal_path.parent / "signal_trials.jsonl",
            hold_only_symbols=list(config.hold_only_symbols),
            core_sleeve_symbol=config.sleeve_symbol if config.sleeve_enabled else "",
            admissible_symbols=admissible_strategy_symbols(config),
        ),
        broker_evidence_provider=BrokerEvidenceProvider(client=client),
        lifecycle_manager=StrategyLifecycleManager(),
        knowledge_admission=KnowledgeAdmission(knowledge_library=knowledge_library),
        startup_reconciler=OrderReconciler(client=client, journal=journal),
        fill_reconciler=FillReconciler(client=client, journal=journal),
        scheduler=MarketScheduler(
            clock_provider=client.get_clock,
            stale_after_seconds=config.stale_after_seconds,
        ),
        reflect_every=config.reflect_every,
    )
    return daemon


def _ollama_curriculum_transport(config: AgentConfig, *, should_stop: Callable[[], bool] | None = None):
    engine = OllamaDecisionEngine(
        base_url=config.ollama_base_url,
        model=config.model,
        gpu_devices=config.gpu_devices,
        # Not the engine default of 120s. Measured on the real curriculum prompt
        # the model takes 118.4s at num_ctx=6144 and 141.9s at 8192, so a 120s
        # timeout sat *inside* the working range: raising the window alone would
        # have converted a truncation failure into a ReadTimeout. The curriculum
        # runs off-hours, so a two-minute correct answer beats a fast wrong one.
        timeout=CURRICULUM_TIMEOUT_S,
    )

    def call(prompt: str, schema: dict) -> str:
        payload = {
            "model": config.model,
            "prompt": prompt,
            "stream": False,
            "format": schema,
            "think": False,
            "options": {"temperature": 0.1, "num_ctx": CURRICULUM_NUM_CTX},
        }
        if should_stop is not None and should_stop():
            raise RuntimeError("curriculum model request refused: daemon stop requested")
        response = engine.transport(f"{engine.base_url}/api/generate", payload, engine.timeout)
        if not isinstance(response, dict):
            raise ValueError(
                f"curriculum model reply was not an object: {type(response).__name__}"
            )
        body = str(response.get("response") or "")
        done = str(response.get("done_reason") or "")
        if body:
            if done == "length":
                # A constrained decode cut off mid-object previously reached _json_load
                # and reported "contained no JSON object", masking context exhaustion.
                try:
                    json.loads(body)
                except ValueError:
                    pass
                else:
                    return body
            else:
                return body

        # An empty or mid-object truncated body used to reach the JSON parser and raise
        # "constrained response contained no JSON object" - hiding whether num_ctx ran out.
        error = str(response.get("error") or "")
        if done == "length":
            prompt_tokens = response.get("prompt_eval_count")
            answer_tokens = response.get("eval_count")
            raise ValueError(
                "curriculum model ran out of context before answering "
                f"(done_reason=length, num_ctx={CURRICULUM_NUM_CTX}, "
                f"prompt_chars={len(prompt)}, prompt_tokens={prompt_tokens}, "
                f"answer_tokens={answer_tokens}); the prompt and the answer schema "
                "did not fit together, so the model had no tokens left to finish"
            )
        if error:
            raise ValueError(f"curriculum model returned an error: {error}")
        raise ValueError(
            "curriculum model returned no body and no cause "
            f"(done_reason={done or 'unset'!r}, keys={sorted(response)})"
        )

    def transport(context):
        return generate_curriculum_task_json(call=call, prompt_context=context)

    return transport


def _ollama_attention_transport(config: AgentConfig, *, should_stop: Callable[[], bool] | None = None):
    """Ask the model which candidates to watch. Returns the raw body; `attention` parses it.

    A separate, much smaller request than the curriculum's: the prompt is a symbol list and
    the schema is two fields, so it does not need the curriculum's context window or its
    two-minute timeout. It uses the decision timeout because it sits in the trading loop -
    a watchlist choice that takes two minutes is a cycle the loop did not spend deciding.
    """
    engine = OllamaDecisionEngine(
        base_url=config.ollama_base_url,
        model=config.model,
        gpu_devices=config.gpu_devices,
        timeout=CURRICULUM_TIMEOUT_S,
    )

    def call(prompt: str, schema: dict) -> object:
        payload = {
            "model": config.model,
            "prompt": prompt,
            "stream": False,
            "format": schema,
            "think": False,
            "options": {"temperature": 0.2, "num_ctx": ATTENTION_NUM_CTX},
        }
        if should_stop is not None and should_stop():
            raise RuntimeError("attention model request refused: daemon stop requested")
        return engine.transport(f"{engine.base_url}/api/generate", payload, engine.timeout)

    return call


def _stop_daemon(config: AgentConfig) -> int:
    pidfile = config.pidfile_path
    if not pidfile.exists():
        print(json.dumps({"error": "no pidfile found", "path": str(pidfile)}, sort_keys=True))
        return 1
    raw_pid = pidfile.read_text(encoding="utf-8").strip()
    if not raw_pid:
        pidfile.unlink()
        print(json.dumps({"cleaned_stale_pidfile": str(pidfile), "reason": "empty pidfile"}, sort_keys=True))
        return 0
    try:
        pid = int(raw_pid)
    except ValueError:
        pidfile.unlink()
        print(json.dumps({"cleaned_stale_pidfile": str(pidfile), "reason": "invalid pid"}, sort_keys=True))
        return 0

    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        if pidfile.exists() and pidfile.read_text(encoding="utf-8").strip() == raw_pid:
            pidfile.unlink()
        print(json.dumps({"already_stopped": pid, "cleaned_stale_pidfile": str(pidfile)}, sort_keys=True))
        return 0
    except PermissionError:
        print(json.dumps({"error": "permission denied", "pid": pid}, sort_keys=True))
        return 1

    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            if pidfile.exists() and pidfile.read_text(encoding="utf-8").strip() == raw_pid:
                pidfile.unlink()
            print(json.dumps({"stopped": pid}, sort_keys=True))
            return 0
        time.sleep(0.1)

    print(json.dumps({"signal_sent": pid, "warning": "process still appears to be running"}, sort_keys=True))
    return 1


def _reconcile(config: AgentConfig) -> int:
    missing = config.missing_alpaca_credentials()
    if missing:
        print(json.dumps({"error": "missing Alpaca credentials", "missing": missing}, sort_keys=True))
        return 1

    try:
        from autopoiesis.broker_client import create_alpaca_client
    except ImportError as exc:
        print(json.dumps({"error": "alpaca-trade-api is not installed", "detail": str(exc)}, sort_keys=True))
        return 1

    client = create_alpaca_client(
        key_id=config.alpaca_api_key or "",
        secret_key=config.alpaca_secret_key or "",
        base_url=config.alpaca_base_url,
    )
    journal = JsonlJournal(config.journal_path, strict=True, lock_timeout=60.0)
    reconciler = OrderReconciler(client=client, journal=journal)
    report = reconciler.reconcile()
    print(json.dumps({
        "matched": report.matched,
        "submitted_order_ids": list(report.submitted_order_ids),
        "broker_open_order_ids": list(report.broker_open_order_ids),
        "extra_broker_orders": list(report.extra_broker_orders),
        "unresolved_client_order_ids": list(report.unresolved_client_order_ids),
        "message": report.message,
    }, indent=2, sort_keys=True))
    return 0 if report.matched else 1


def _ingest_evidence(config: AgentConfig) -> int:
    client = _paper_client(config)
    if client is None:
        return 1
    now = datetime.now(tz=timezone.utc)
    batch = BrokerEvidenceProvider(client=client).ingest(window_start=now - timedelta(days=30), window_end=now)
    journal = JsonlJournal(config.journal_path, strict=True, lock_timeout=60.0)
    journal.append_event(
        JournalEvent(
            event_id=str(uuid4()),
            event_type="BROKER_EVIDENCE_INGESTED",
            timestamp=now,
            status="SUCCESS" if batch.status != "FAILED" else "FAILED",
            message=batch.status.lower(),
            payload=batch.model_dump(mode="json"),
        )
    )
    print(batch.model_dump_json(indent=2))
    return 0 if batch.status != "FAILED" else 1


def _ingest_owner_history(config: AgentConfig) -> int:
    """Journal the account owner's fills of allowlisted symbols, from the whole history.

    Read-only. Pages through every FILL activity the paper account has, keeps those of
    allowlisted symbols whose order the agent never journalled, and records them so the
    evaluator can price an agent sale that went beyond the agent's own lots - the 29 SPY
    shares sold on 2026-09-28 - against the owner's lots as they stood at that moment.
    """
    client = _paper_client(config)
    if client is None:
        return 1
    journal = JsonlJournal(config.journal_path, strict=True, lock_timeout=60.0)
    agent_orders = {r.execution.order_id for r in journal.read_all() if r.execution.order_id}
    agent_orders |= {
        str(e.payload.get("order_id")) for e in journal.read_events()
        if e.event_type in {
            "ORDER_FILL_CONFIRMED", "ORDER_FILL_SNAPSHOT",
            "ORDER_SUBMISSION_ACKNOWLEDGED", "ORDER_SUBMISSION_RESOLVED",
        }
        and e.payload.get("order_id")
    }
    fills = BrokerEvidenceProvider(client=client).fetch_all_fills()
    owner = [
        f for f in fills
        if f.symbol in config.allowlist and f.order_id not in agent_orders
    ]
    now = datetime.now(tz=timezone.utc)
    journal.append_event(
        JournalEvent(
            event_id=str(uuid4()), event_type="BROKER_EVIDENCE_INGESTED", timestamp=now,
            status="SUCCESS",
            message=f"owner history: {len(owner)} owner fill(s) of {len(fills)} account fill(s)",
            payload={
                OWNER_FILLS_KEY: [f.model_dump(mode="json") for f in owner],
                "account_fills": len(fills),
                "agent_order_ids": len(agent_orders),
            },
        )
    )
    print(f"{len(owner)} owner fill(s) of allowlisted symbols journalled, of {len(fills)} account fill(s)")
    return 0


def _agent_open_lots(journal: JsonlJournal) -> dict[str, dict[str, object]]:
    """Open lots the agent still holds, by symbol, from broker-confirmed fills.

    The decision context previously carried market_value but no cost, so the model
    could not tell whether the position it held was in profit. Every price here is
    one the broker reported on a fill the reconciler re-polled to a terminal state.

    Sells consume buys. They did not: every activity was appended and then summed,
    so `quantity` was buys + sells and **selling increased the reported position**.
    On this journal that reported 116 SPY shares against a broker holding of 17, in
    the same context that also carries `positions` saying 17 and `sellable_quantity`
    saying 17. The model was handed three numbers for one fact and two of them
    contradicted the broker; `average_cost` and `unrealized_pnl` were then computed
    over that invented average, so the one number that would have told the model
    whether it was up or down was the one number it could not use.

    When sells outrun the buys this journal can see, the shortfall was liquidated
    from shares acquired before it - 29 SPY belonging to the account owner, which
    `_agent_holding` documents. Nothing here can price those, so `average_price` is
    omitted rather than averaged over buys and sells together: the consumer already
    skips a lot without one, and a missing average is honest where a fabricated one
    is not. `sellable_quantity` remains the authority for how many shares can
    actually be sold.
    """
    records = journal.read_all()
    by_symbol: dict[str, list] = {}
    for activity in confirmed_fill_activities(journal, records):
        by_symbol.setdefault(activity.symbol, []).append(activity)

    out: dict[str, dict[str, object]] = {}
    for symbol, activities in by_symbol.items():
        activities.sort(key=lambda a: a.transaction_time)
        # FIFO: the oldest buys are the ones a sell liquidates, so the average is
        # over the shares that survived rather than over everything ever traded.
        lots: list[list[float]] = []
        unpriced_sold = 0.0
        for activity in activities:
            if activity.side == "BUY":
                lots.append([activity.quantity, activity.price])
                continue
            remaining = activity.quantity
            while remaining > 0 and lots:
                take = min(remaining, lots[0][0])
                lots[0][0] -= take
                remaining -= take
                if lots[0][0] <= 0:
                    lots.pop(0)
            if remaining > 0:
                # Liquidated shares this journal never saw bought.
                unpriced_sold += remaining

        total = sum(quantity for quantity, _ in lots)
        if total <= 0:
            continue
        lot: dict[str, object] = {
            "quantity": total,
            "fill_count": len(activities),
            "source": "broker_confirmed_fills",
        }
        if unpriced_sold:
            lot["cost_basis_incomplete"] = True
            lot["unpriced_sold_quantity"] = round(unpriced_sold, 4)
        else:
            lot["average_price"] = round(
                sum(quantity * price for quantity, price in lots) / total, 4
            )
        out[symbol] = lot
    return out


def _evidence_report(config: AgentConfig) -> int:
    journal = JsonlJournal(config.journal_path, strict=True, lock_timeout=60.0)
    batch = _latest_evidence_batch(journal)
    report = DeterministicEvaluator().evaluate(
        journal.read_all(), evidence=batch,
        seeded_fills=confirmed_fill_activities(journal, journal.read_all()),
        owner_fills=owner_fill_activities(journal),
    )
    event_status: JournalEventStatus = (
        "SUCCESS" if report.pnl_evidence != PNL_EVIDENCE_MISSING else "SKIPPED"
    )
    journal.append_event(
        JournalEvent(
            event_id=str(uuid4()),
            event_type=(
                "PNL_EVIDENCE_RECORDED" if event_status == "SUCCESS" else "PNL_EVIDENCE_FAILED"
            ),
            timestamp=datetime.now(tz=timezone.utc),
            status=event_status,
            message=report.pnl_evidence,
            payload=compact_report_payload(report.model_dump(mode="json"), strategy_metrics=False),
        )
    )
    print(report.model_dump_json(indent=2))
    return 0


def _verify_profit_target(config: AgentConfig) -> int:
    journal = JsonlJournal(config.journal_path, strict=True, lock_timeout=60.0)
    batch = _latest_evidence_batch(journal)
    report = DeterministicEvaluator().evaluate(
        journal.read_all(), evidence=batch, seeded_fills=confirmed_fill_activities(journal),
        owner_fills=owner_fill_activities(journal),
    )
    pnl = report.pnl
    # Broker account history establishes provenance, not the agent's capital or return.
    result = {
        "target_daily_return_pct": config.profit_target_return_pct,
        "pnl_evidence": report.pnl_evidence,
        "satisfied": False,
        "status": "unproven",
        "comparison_status": "UNKNOWN",
        "comparison_reason": "agent allocation, cash flows and aligned rolling equity history are unavailable",
        "exit_code": 2,
        "account_return_pct": None if pnl is None else pnl.account_return_pct,
        "account_return_scope": "account_only_diagnostic",
        "paper_only": config.mode == "paper",
    }
    print(json.dumps(result, indent=2, sort_keys=True))
    return 2


def _latest_evidence_batch(journal: JsonlJournal) -> BrokerEvidenceBatch | None:
    return latest_evidence_batch(journal)


def _paper_client(config: AgentConfig):
    missing = config.missing_alpaca_credentials()
    if missing:
        print(json.dumps({"error": "missing Alpaca credentials", "missing": missing}, sort_keys=True))
        return None
    if not config.is_paper_endpoint():
        print(json.dumps({"error": "Alpaca base URL must be paper trading"}, sort_keys=True))
        return None
    try:
        from autopoiesis.broker_client import create_alpaca_client
    except ImportError as exc:
        print(json.dumps({"error": "alpaca-trade-api is not installed", "detail": str(exc)}, sort_keys=True))
        return None
    return create_alpaca_client(
        key_id=config.alpaca_api_key or "",
        secret_key=config.alpaca_secret_key or "",
        base_url=config.alpaca_base_url,
    )


def _requested_gpus_visible(gpu_devices: str) -> bool:
    requested = {item.strip() for item in gpu_devices.split(",") if item.strip()}
    if not requested:
        return False
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=index", "--format=csv,noheader"],
            check=True,
            capture_output=True,
            text=True,
        )
    except Exception:
        return False
    indexes = {line.strip() for line in result.stdout.splitlines() if line.strip()}
    return requested.issubset(indexes)


if __name__ == "__main__":
    raise SystemExit(main())
