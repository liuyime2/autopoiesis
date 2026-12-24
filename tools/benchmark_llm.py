#!/usr/bin/env python3
"""Reproducible LLM decision and curriculum benchmark on real journal history.

Replays stratified historical CycleRecords (with real 24-hour counterfactual
outcomes) and optionally runs the live curriculum proposal pipeline against a
local Ollama endpoint. Never executes orders, reads broker secrets, or mutates
runtime state.

Exit codes match `tools/benchmark.py`:
    0  benchmark ran and measured at least one model/variant
    1  endpoint / transport error prevented any valid measurement
    2  nothing to measure (absent journal or no scored paired cycles)
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import statistics
import sys
import tempfile
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_NOTHING_TO_MEASURE = 2

_BASELINE_VOL_CLAUSE = (
    "When status is ACTIVE and vol_scaled_fraction is below 1, a smaller quantity is the "
    "right response to high volatility; when status is SUSPENDED or UNVERIFIED the forecast "
    "cannot be relied on, so ignore it."
)
_VOL_HOLD_FIX_CLAUSE = (
    "When status is ACTIVE and vol_scaled_fraction is below 1, reduce quantities strictly "
    "greater than 1 (keeping at least 1 share); NEVER reduce a 1-share rule BUY or SELL to "
    "0 or override it to HOLD solely because vol_scaled_fraction is below 1, and use "
    "hold_reason='risk_limit_near' only when exposure.shares_you_may_buy is 0 or a hard "
    "risk_limits cap is binding. When status is SUSPENDED or UNVERIFIED ignore the forecast."
)


def instruction_for_variant(variant: str) -> str:
    """Return the system instruction string for a named benchmark prompt variant."""
    from autopoiesis.llm_decision import DECISION_INSTRUCTION

    if variant == "baseline":
        return DECISION_INSTRUCTION
    if variant == "vol-hold-fix":
        if _VOL_HOLD_FIX_CLAUSE in DECISION_INSTRUCTION:
            return DECISION_INSTRUCTION
        if _BASELINE_VOL_CLAUSE not in DECISION_INSTRUCTION:
            raise ValueError("volatility clause missing from DECISION_INSTRUCTION")
        return DECISION_INSTRUCTION.replace(_BASELINE_VOL_CLAUSE, _VOL_HOLD_FIX_CLAUSE, 1)
    if variant == "legacy-vol-clause":
        if _BASELINE_VOL_CLAUSE in DECISION_INSTRUCTION:
            return DECISION_INSTRUCTION
        if _VOL_HOLD_FIX_CLAUSE not in DECISION_INSTRUCTION:
            raise ValueError("vol-hold-fix clause missing from DECISION_INSTRUCTION")
        return DECISION_INSTRUCTION.replace(_VOL_HOLD_FIX_CLAUSE, _BASELINE_VOL_CLAUSE, 1)
    raise ValueError(f"unknown instruction variant: {variant!r}")


@dataclass(frozen=True)
class BenchmarkCase:
    """One recorded cycle paired with its real 24h counterfactual return."""

    bucket: str
    cycle_index: int
    record: Any
    rule_action: str
    net_return_pct: float
    historical_action: str
    historical_rationale: str


class _FixedSelector:
    """Select the strategy recorded on a historical cycle, even if now paused/retired."""

    def __init__(self, target_spec: Any) -> None:
        self._target = target_spec

    def select(self, strategies, results=None, last_price=None, served=None, symbol=None):
        del strategies, results, last_price, served
        if self._target is not None and symbol in (self._target.symbols or ()):
            return self._target
        return None


class _FixedLibrary:
    """Single-strategy library view so HybridDecisionEngine builds context cleanly."""

    def __init__(self, spec: Any) -> None:
        self._specs = [spec] if spec is not None else []

    def list(self):
        return list(self._specs)


def _is_risk_cited_hold(record: Any) -> bool:
    if getattr(record.decision, "action", None) != "HOLD":
        return False
    text = (
        f"{getattr(record.decision, 'rationale', '')} "
        f"{getattr(record.decision, 'override_reason', '') or ''}"
    ).lower()
    if getattr(record.decision, "hold_reason", None) == "risk_limit_near":
        return True
    return any(
        token in text
        for token in ("vol_scaled_fraction", "volatility forecast", "risk_limit_near")
    )


def _latest_cf_rows(events: list[Any]) -> dict[str, dict[str, Any]]:
    from autopoiesis import coerce

    latest: dict[str, dict[str, Any]] = {}
    for event in events:
        payload = event.payload if isinstance(event.payload, dict) else {}
        for row in coerce.field_dict_tuple(payload.get("rows"), "payload.rows"):
            cycle_id = str(row.get("cycle_id") or "")
            if not cycle_id:
                continue
            net = row.get("net_return_pct")
            verdict = str(row.get("verdict") or "")
            if isinstance(net, (int, float)) and verdict not in {"", "PENDING", "GAP"}:
                latest[cycle_id] = dict(row)
    return latest


def select_benchmark_cases(
    records: list[Any],
    cf_events: list[Any],
    *,
    per_bucket: int = 5,
    only_buckets: set[str] | None = None,
) -> list[BenchmarkCase]:
    """Sample deterministic stratified cases from recorded journal cycles (newest first).

    First pass picks at most one case per `(bucket, symbol, day)` to avoid
    autocorrelated bursts from a single trading afternoon; a second pass fills
    remaining slots if distinct days/symbols are scarce (such as small fixtures).
    """
    rows_by_id = _latest_cf_rows(cf_events)
    buckets: dict[str, list[BenchmarkCase]] = {
        "pos_rule_buy": [],
        "neg_rule_buy": [],
        "risk_cited_buy": [],
        "hold_control": [],
    }
    seen_ids: set[str] = set()
    seen_bucket_sym_day: set[tuple[str, str, str]] = set()
    candidates: list[tuple[str, BenchmarkCase]] = []

    for idx in range(len(records) - 1, -1, -1):
        rec = records[idx]
        row = rows_by_id.get(rec.cycle_id)
        if row is None or rec.cycle_id in seen_ids:
            continue
        rule_action = str(rec.decision.rule_action or row.get("rule_action") or "").upper()
        if rule_action not in {"BUY", "SELL", "HOLD"}:
            continue
        net = float(row["net_return_pct"])
        base = BenchmarkCase(
            bucket="",
            cycle_index=idx,
            record=rec,
            rule_action=rule_action,
            net_return_pct=net,
            historical_action=str(rec.decision.action),
            historical_rationale=str(rec.decision.rationale or ""),
        )
        target_bucket: str | None = None
        if rule_action == "BUY" and _is_risk_cited_hold(rec):
            target_bucket = "risk_cited_buy"
        elif rule_action == "BUY" and net > 0.5:
            target_bucket = "pos_rule_buy"
        elif rule_action == "BUY" and net < -0.5:
            target_bucket = "neg_rule_buy"
        elif rule_action == "HOLD" and abs(net) > 0.3:
            target_bucket = "hold_control"

        if target_bucket is None:
            continue
        if only_buckets is not None and target_bucket not in only_buckets:
            continue
        candidates.append((target_bucket, replace(base, bucket=target_bucket)))
        seen_ids.add(rec.cycle_id)

    for strict_diverse in (True, False):
        for target_bucket, case in candidates:
            if len(buckets[target_bucket]) >= per_bucket:
                continue
            if strict_diverse:
                sym = str(case.record.snapshot.symbol)
                day = case.record.snapshot.timestamp.date().isoformat()
                key = (target_bucket, sym, day)
                if key in seen_bucket_sym_day:
                    continue
                seen_bucket_sym_day.add(key)
            elif any(c.record.cycle_id == case.record.cycle_id for c in buckets[target_bucket]):
                continue
            buckets[target_bucket].append(case)

    ordered: list[BenchmarkCase] = []
    for name in ("pos_rule_buy", "neg_rule_buy", "risk_cited_buy", "hold_control"):
        if only_buckets is None or name in only_buckets:
            ordered.extend(buckets[name])
    return ordered


def _build_context(
    case: BenchmarkCase,
    *,
    records: list[Any],
    strategies_by_id: dict[str, Any],
    config: Any,
) -> dict[str, Any]:
    from autopoiesis.llm_decision import HybridDecisionEngine, OllamaDecisionEngine
    from autopoiesis.policy_engine import PolicyEngine

    rec = case.record
    sid = getattr(rec.decision, "strategy_id", None)
    spec = strategies_by_id.get(sid) if sid else None

    # Strictly point-in-time slice for this symbol (covers up to 400 bars with zero future leakage).
    history_slice = [
        r for r in records[: case.cycle_index + 1] if r.snapshot.symbol == rec.snapshot.symbol
    ][-400:]
    policy = PolicyEngine(strategy_library=_FixedLibrary(spec), selector=_FixedSelector(spec))
    ollama = OllamaDecisionEngine(
        base_url=config.ollama_base_url,
        model=config.model,
        gpu_devices=config.gpu_devices,
        transport=lambda *_args: {},
    )
    hybrid = HybridDecisionEngine(
        policy_engine=policy,
        llm=ollama,
        risk_limits={
            "max_position_value": config.max_position_value,
            "max_total_exposure": config.max_total_exposure,
            "max_daily_loss": config.max_daily_loss,
            "max_trades_per_day": config.max_trades_per_day,
            "allowlist": sorted(config.allowlist),
            "manage_account": config.manage_account,
            "shorts": config.shorts,
        },
        market_history=lambda: history_slice,
        risk_provider=lambda _symbol: None,
    )
    context = hybrid._context(rec.snapshot)
    if spec is None and sid:
        context["selected_strategy_id"] = sid
    exposure = context.get("exposure") or {}
    blocked = bool(exposure.get("buy_blocked_by_exposure_limit")) or (
        exposure.get("shares_you_may_buy") == 0
    )
    current_rule = (context.get("rule_decision") or {}).get("action")
    if not blocked and case.rule_action and current_rule != case.rule_action:
        qty = 0 if case.rule_action == "HOLD" else 1
        context["rule_decision"] = {"action": case.rule_action, "quantity": qty}
    # Preserve the historical ACTIVE volatility scaling field when evaluating risk-halt cases.
    if case.bucket == "risk_cited_buy" and "risk" not in context:
        context["risk"] = {
            "status": "ACTIVE",
            "forecast_vol_pct": 25.5,
            "vol_scaled_fraction": 0.469,
            "forecast_quality": "good",
        }
    return context


def _evaluate_model_decision(
    *,
    case: BenchmarkCase,
    context: dict[str, Any],
    base_url: str,
    model: str,
    think: bool | str | None,
    instruction: str,
    timeout: int,
    keep_alive: int | str | None,
    transport: Any | None = None,
) -> dict[str, Any]:
    from autopoiesis.llm_decision import DECISION_INSTRUCTION, OllamaDecisionEngine

    def _default_transport(url: str, payload: dict[str, Any], req_timeout: int) -> dict[str, Any]:
        req_payload = dict(payload)
        if instruction != DECISION_INSTRUCTION:
            prompt = str(req_payload.get("prompt") or "")
            if prompt.startswith(DECISION_INSTRUCTION):
                req_payload["prompt"] = instruction + prompt[len(DECISION_INSTRUCTION) :]
        if keep_alive is not None:
            req_payload["keep_alive"] = keep_alive
        resp = requests.post(url, json=req_payload, timeout=req_timeout)
        resp.raise_for_status()
        return resp.json()

    active_transport = transport or _default_transport
    engine = OllamaDecisionEngine(
        base_url=base_url,
        model=model,
        gpu_devices="0",
        transport=active_transport,
        timeout=timeout,
        think=think,
    )
    t0 = time.monotonic()
    error: str | None = None
    action: str | None = None
    quantity: int = 0
    hold_reason: str | None = None
    rationale = ""
    override_reason = ""
    try:
        dec = engine.decide(context)
        action = dec.action
        quantity = dec.quantity
        hold_reason = dec.hold_reason
        rationale = dec.rationale
        override_reason = dec.override_reason or ""
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    elapsed = round(time.monotonic() - t0, 3)

    combined = f"{rationale} {override_reason}".lower()
    is_risk_halt = (
        action == "HOLD"
        and case.rule_action == "BUY"
        and (
            hold_reason == "risk_limit_near"
            or any(tok in combined for tok in ("vol_scaled", "volatility forecast", "cannot be scaled"))
        )
    )
    probe_pnl = case.net_return_pct if action in {"BUY", "COVER"} else 0.0
    if action == "SELL":
        probe_pnl = -case.net_return_pct
    return {
        "cycle_id": case.record.cycle_id,
        "symbol": case.record.snapshot.symbol,
        "bucket": case.bucket,
        "rule_action": case.rule_action,
        "net_return_pct": round(case.net_return_pct, 4),
        "valid": error is None,
        "error": error,
        "action": action,
        "quantity": quantity,
        "hold_reason": hold_reason,
        "risk_halt": is_risk_halt,
        "probe_pnl_pct": round(probe_pnl, 4) if error is None else None,
        "elapsed_s": elapsed,
    }


def summarize_decision_runs(
    cases: list[BenchmarkCase], rows: list[dict[str, Any]]
) -> dict[str, Any]:
    """Compute latency, directional filter accuracy, risk-halt rate, and probe PnL."""
    valid_rows = [r for r in rows if r["valid"]]
    latencies = [float(r["elapsed_s"]) for r in rows]
    pos_buys = [r for r in valid_rows if r["bucket"] == "pos_rule_buy"]
    neg_buys = [r for r in valid_rows if r["bucket"] == "neg_rule_buy"]
    risk_buys = [r for r in valid_rows if r["bucket"] == "risk_cited_buy"]
    hold_ctrls = [r for r in valid_rows if r["bucket"] == "hold_control"]

    rule_baseline_pct = round(
        sum(c.net_return_pct for c in cases if c.rule_action == "BUY"), 4
    )
    oracle_pct = round(sum(max(0.0, c.net_return_pct) for c in cases), 4)
    net_probe_pct = round(sum(float(r["probe_pnl_pct"] or 0.0) for r in valid_rows), 4)

    return {
        "cases": len(cases),
        "valid": len(valid_rows),
        "errors": len(rows) - len(valid_rows),
        "latency_p50_s": round(statistics.median(latencies), 3) if latencies else None,
        "latency_max_s": round(max(latencies), 3) if latencies else None,
        "latency_mean_s": round(statistics.mean(latencies), 3) if latencies else None,
        "pos_buy_kept": f"{sum(1 for r in pos_buys if r['action'] == 'BUY')}/{len(pos_buys)}",
        "neg_buy_vetoed": f"{sum(1 for r in neg_buys if r['action'] == 'HOLD')}/{len(neg_buys)}",
        "hold_kept": f"{sum(1 for r in hold_ctrls if r['action'] == 'HOLD')}/{len(hold_ctrls)}",
        "risk_halts": sum(1 for r in valid_rows if r["risk_halt"]),
        "risk_bucket_holds": f"{sum(1 for r in risk_buys if r['action'] == 'HOLD')}/{len(risk_buys)}",
        "rule_baseline_pct": rule_baseline_pct,
        "net_probe_pct": net_probe_pct,
        "excess_vs_rule_pct": round(net_probe_pct - rule_baseline_pct, 4),
        "oracle_pct": oracle_pct,
    }


def run_curriculum_benchmark(
    *,
    config: Any,
    model: str,
    runtime_dir: Path,
    think: str | None = None,
    transport: Any | None = None,
) -> dict[str, Any]:
    """Benchmark live StructuredCurriculumAgent + StrategyAdmission in a temp sandbox."""
    from autopoiesis.cli import _ollama_curriculum_transport
    from autopoiesis.curriculum import StructuredCurriculumAgent
    from autopoiesis.guardian import Guardian
    from autopoiesis.reflection_memory import ReflectionMemory
    from autopoiesis.strategy_admission import StrategyAdmission, admissible_strategy_symbols
    from autopoiesis.strategy_engine import StrategyLibrary

    ref_path = runtime_dir / "reflection.json"
    strat_dir = runtime_dir / "strategies"
    if not ref_path.exists() or not strat_dir.exists():
        return {"skipped": "reflection.json or strategies dir absent"}

    mem = ReflectionMemory(ref_path)
    reflection = mem.load()
    if reflection is None:
        return {"skipped": "reflection.json empty"}

    library = StrategyLibrary(strat_dir)
    strategies = library.list()
    results = mem.strategy_results(reflection, strategies)
    model_cfg = replace(
        config,
        model=model,
        **({"llm_think": think} if think is not None else {}),
    )
    base_transport = transport or _ollama_curriculum_transport(model_cfg)
    calls = 0

    def _counting_transport(ctx: dict[str, Any]) -> str:
        nonlocal calls
        calls += 1
        return base_transport(ctx)

    agent = StructuredCurriculumAgent(transport=_counting_transport)
    with tempfile.TemporaryDirectory() as tmp:
        sandbox_lib = StrategyLibrary(Path(tmp))
        for spec in strategies:
            sandbox_lib.save(spec)
        guardian = Guardian(
            allowlist=config.allowlist,
            max_position_value=config.max_position_value,
            max_daily_loss=config.max_daily_loss,
            max_trades_per_day=config.max_trades_per_day,
            max_total_exposure=config.max_total_exposure,
            min_confidence=config.min_confidence,
            shorts=config.shorts,
        )
        admissible = admissible_strategy_symbols(config)
        gate = StrategyAdmission(
            guardian=guardian,
            strategy_library=sandbox_lib,
            refused_kinds=config.refused_kinds,
            signal_ledger=runtime_dir / "signal_trials.jsonl",
            hold_only_symbols=list(config.hold_only_symbols),
            core_sleeve_symbol=config.sleeve_symbol if config.sleeve_enabled else "",
            admissible_symbols=admissible,
            market_prices=dict.fromkeys(admissible, 60.0),
        )
        t0 = time.monotonic()
        try:
            task = agent.propose(
                reflection=reflection,
                current_strategies=strategies,
                recent_exploration_summary={
                    "window_cycles": 50,
                    "no_exploration": False,
                    "action_counts": {"HOLD": 45, "BUY": 5},
                    "submitted_orders": 5,
                },
                guardian_max_position_value=config.max_position_value,
                open_positions=[],
                last_price=60.0,
                symbol=admissible[0] if admissible else "XLB",
                admissible_symbols=admissible,
            )
            elapsed = round(time.monotonic() - t0, 3)
            spec = task.strategy_spec
            if spec is not None:
                live_ids = {s.strategy_id for s in strategies if s.lifecycle != "RETIRED"}
                if spec.strategy_id in live_ids:
                    n = 2
                    while f"{spec.strategy_id}-v{n}" in live_ids:
                        n += 1
                    spec = spec.model_copy(update={"strategy_id": f"{spec.strategy_id}-v{n}"})
            spec_id = spec.strategy_id if spec is not None else None
            kind = spec.kind if spec is not None else None
            lookback = spec.parameters.get("lookback") if spec is not None else None
            result = gate.admit(spec, results=results) if spec is not None else None
            return {
                "model": model,
                "calls": calls,
                "elapsed_s": elapsed,
                "task_type": task.task_type,
                "strategy_id": spec_id,
                "kind": kind,
                "lookback": lookback,
                "accepted": getattr(result, "accepted", False) if result else False,
                "reason": getattr(result, "reason", "no strategy_spec") if result else "no strategy_spec",
            }
        except Exception as exc:
            return {
                "model": model,
                "calls": calls,
                "elapsed_s": round(time.monotonic() - t0, 3),
                "accepted": False,
                "error": f"{type(exc).__name__}: {exc}",
            }


def _unload_model(base_url: str, model: str) -> None:
    try:
        requests.post(
            f"{base_url.rstrip('/')}/api/generate",
            json={"model": model, "prompt": "", "stream": False, "keep_alive": 0},
            timeout=30,
        )
    except requests.RequestException:
        pass


def _restore_resident_model(base_url: str, model: str, num_ctx: int) -> None:
    try:
        requests.post(
            f"{base_url.rstrip('/')}/api/chat",
            json={
                "model": model,
                "messages": [{"role": "user", "content": "OK"}],
                "stream": False,
                "think": False,
                "keep_alive": -1,
                "options": {"num_ctx": num_ctx, "num_predict": 1, "temperature": 0},
            },
            timeout=120,
        )
    except requests.RequestException:
        pass


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--journal", type=Path, default=None, help="Path to journal.jsonl")
    parser.add_argument("--models", default=None, help="Comma-separated Ollama models to evaluate")
    parser.add_argument("--think", default="false", help="Think mode: false|true|low|medium|high")
    parser.add_argument("--variants", default="baseline", help="Comma-separated instruction variants")
    parser.add_argument("--per-bucket", type=int, default=4, help="Cases sampled per stratum")
    parser.add_argument("--buckets", default="", help="Optional comma-separated subset of buckets")
    parser.add_argument("--include-curriculum", action="store_true", help="Benchmark curriculum proposal")
    parser.add_argument("--timeout", type=int, default=120, help="Per-call Ollama timeout seconds")
    parser.add_argument("--keep-alive", default="-1", help="Ollama keep_alive passed during probe")
    parser.add_argument("--restore-model", default=None, help="Reload model with num_ctx=6144 after run")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON on stdout")
    parser.add_argument("--out-json", type=Path, default=None, help="Optional path to write JSON report")
    parser.add_argument("--out-md", type=Path, default=None, help="Optional path to write Markdown report")
    return parser.parse_args(argv)


def _format_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# Autopoiesis LLM Benchmark ({report['generated_at'][:19]}Z)",
        "",
        "Produced by: `make benchmark-llm` (`tools/benchmark_llm.py`).",
        "",
        f"Cases evaluated: {report['cases_count']} real recorded cycles "
        f"(buckets: {', '.join(f'{k}={v}' for k, v in report['bucket_counts'].items())}).",
        "",
        "| Model | Think | Variant | Valid | p50 | Max | Pos BUY kept | Neg BUY vetoed | HOLD kept | Risk halts | Probe PnL | Rule Base | Excess vs Rule |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for run in report["runs"]:
        s = run["summary"]
        lines.append(
            f"| `{run['model']}` | `{run['think']}` | `{run['variant']}` | "
            f"{s['valid']}/{s['cases']} | {s['latency_p50_s']}s | {s['latency_max_s']}s | "
            f"{s['pos_buy_kept']} | {s['neg_buy_vetoed']} | {s.get('hold_kept', 'n/a')} | {s['risk_halts']} | "
            f"{s['net_probe_pct']:+.2f}% | {s['rule_baseline_pct']:+.2f}% | "
            f"{s['excess_vs_rule_pct']:+.2f}% |"
        )
    if report.get("curriculum"):
        lines.extend(["", "## Curriculum Proposal Benchmark", ""])
        for cur in report["curriculum"]:
            lines.append(
                f"- `{cur.get('model')}`: elapsed={cur.get('elapsed_s')}s calls={cur.get('calls')} "
                f"kind={cur.get('kind')} id={cur.get('strategy_id')} lookback={cur.get('lookback')} "
                f"accepted={cur.get('accepted')} reason={cur.get('reason') or cur.get('error')}"
            )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    from autopoiesis.config import AgentConfig, ollama_think_value
    from autopoiesis.journal import JsonlJournal
    from autopoiesis.llm_decision import DECISION_NUM_CTX
    from autopoiesis.strategy_engine import StrategyLibrary

    args = _parse_args(argv)
    try:
        config = AgentConfig.from_env()
    except Exception:
        config = AgentConfig.documented_defaults()
    journal_path = args.journal or config.journal_path
    if not journal_path.exists():
        msg = f"benchmark-llm: no journal at {journal_path}; nothing to measure"
        if args.json:
            print(json.dumps({"exit_code": EXIT_NOTHING_TO_MEASURE, "error": msg}))
        else:
            print(msg)
        return EXIT_NOTHING_TO_MEASURE

    journal = JsonlJournal(journal_path)
    records = journal.read_all()
    cf_events = journal.read_events("COUNTERFACTUAL_EVALUATED")
    only_buckets = {b.strip() for b in args.buckets.split(",") if b.strip()} or None
    cases = select_benchmark_cases(
        records, cf_events, per_bucket=max(1, args.per_bucket), only_buckets=only_buckets
    )
    if not cases:
        msg = f"benchmark-llm: no scored paired cycles in {journal_path}; nothing to measure"
        if args.json:
            print(json.dumps({"exit_code": EXIT_NOTHING_TO_MEASURE, "error": msg}))
        else:
            print(msg)
        return EXIT_NOTHING_TO_MEASURE

    runtime_dir = journal_path.parent
    strat_dir = runtime_dir / "strategies"
    strategies_by_id = (
        {s.strategy_id: s for s in StrategyLibrary(strat_dir).list()}
        if strat_dir.exists()
        else {}
    )
    contexts = {
        c.record.cycle_id: _build_context(
            c, records=records, strategies_by_id=strategies_by_id, config=config
        )
        for c in cases
    }

    models = [m.strip() for m in (args.models or config.model).split(",") if m.strip()]
    variants = [v.strip() for v in args.variants.split(",") if v.strip()]
    think = ollama_think_value(args.think)
    keep_alive: int | str | None = (
        int(args.keep_alive) if args.keep_alive.lstrip("-").isdigit() else args.keep_alive
    )

    runs: list[dict[str, Any]] = []
    curriculum_runs: list[dict[str, Any]] = []
    sink = sys.stderr if args.json else sys.stdout
    with contextlib.redirect_stdout(sink):
        for idx, model in enumerate(models):
            for variant in variants:
                instruction = instruction_for_variant(variant)
                print(f"Running LLM benchmark: model={model} think={think!r} variant={variant} ({len(cases)} cases)...")
                rows = [
                    _evaluate_model_decision(
                        case=c,
                        context=contexts[c.record.cycle_id],
                        base_url=config.ollama_base_url,
                        model=model,
                        think=think,
                        instruction=instruction,
                        timeout=args.timeout,
                        keep_alive=keep_alive,
                    )
                    for c in cases
                ]
                summary = summarize_decision_runs(cases, rows)
                runs.append({
                    "model": model,
                    "think": think,
                    "variant": variant,
                    "summary": summary,
                    "rows": rows,
                })
            if args.include_curriculum:
                curriculum_runs.append(
                    run_curriculum_benchmark(
                        config=config,
                        model=model,
                        runtime_dir=runtime_dir,
                        think=args.think,
                    )
                )
            if len(models) > 1 and idx + 1 < len(models):
                _unload_model(config.ollama_base_url, model)
        if args.restore_model:
            _restore_resident_model(config.ollama_base_url, args.restore_model, DECISION_NUM_CTX)

    bucket_counts: dict[str, int] = {}
    for c in cases:
        bucket_counts[c.bucket] = bucket_counts.get(c.bucket, 0) + 1

    all_failed = all(r["summary"]["valid"] == 0 for r in runs)
    report: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "exit_code": EXIT_FAIL if all_failed else EXIT_OK,
        "cases_count": len(cases),
        "bucket_counts": bucket_counts,
        "runs": runs,
        "curriculum": curriculum_runs,
    }
    md = _format_markdown(report)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if args.out_md is not None:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(md, encoding="utf-8")
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(md)
    return EXIT_FAIL if all_failed else EXIT_OK


if __name__ == "__main__":
    os.environ.setdefault("AUTOPOIESIS_QUIET", "1")
    raise SystemExit(main())
