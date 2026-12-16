"""Tests for `tools/benchmark_llm.py` - reproducible LLM decision and prompt benchmarks."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "tools" / "benchmark_llm.py"


def _load():
    spec = importlib.util.spec_from_file_location("benchmark_llm_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_absent_journal_exits_nothing_to_measure(tmp_path):
    missing = tmp_path / "missing-journal.jsonl"
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(
            [str(REPO / "src"), *os.environ.get("PYTHONPATH", "").split(os.pathsep)]
        ),
    }
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--journal", str(missing), "--json"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == _load().EXIT_NOTHING_TO_MEASURE == 2
    payload = json.loads(proc.stdout)
    assert payload["exit_code"] == 2


def test_instruction_variants_keep_core_rules_and_fix_one_share_vol_halt():
    mod = _load()
    base = mod.instruction_for_variant("baseline")
    fixed = mod.instruction_for_variant("vol-hold-fix")
    legacy = mod.instruction_for_variant("legacy-vol-clause")
    assert base == fixed
    assert legacy != fixed
    assert "NEVER reduce a 1-share rule BUY or SELL" in fixed
    assert "hold_reason='risk_limit_near'" in fixed
    assert "a smaller quantity is the right response to high volatility" in legacy


def test_stratified_case_selection_and_scoring_metrics():
    mod = _load()

    def _rec(cid: str, action: str, rule_action: str, rationale: str, hr: str | None = None):
        return SimpleNamespace(
            cycle_id=cid,
            snapshot=SimpleNamespace(symbol="SPY", timestamp=datetime(2026, 12, 2, tzinfo=timezone.utc)),
            decision=SimpleNamespace(
                action=action,
                rule_action=rule_action,
                rationale=rationale,
                override_reason=None,
                hold_reason=hr,
            ),
        )

    records = [
        _rec("c1", "BUY", "BUY", "ok"),
        _rec("c2", "BUY", "BUY", "bad"),
        _rec("c3", "HOLD", "BUY", "vol_scaled_fraction 0.469 stops 1 share", "risk_limit_near"),
        _rec("c4", "HOLD", "HOLD", "quiet"),
    ]
    cf_events = [
        SimpleNamespace(
            payload={
                "rows": [
                    {"cycle_id": "c1", "net_return_pct": 1.4, "verdict": "GOOD_TRADE", "rule_action": "BUY"},
                    {"cycle_id": "c2", "net_return_pct": -1.1, "verdict": "FALSE_TRADE", "rule_action": "BUY"},
                    {"cycle_id": "c3", "net_return_pct": 0.8, "verdict": "GOOD_HOLD", "rule_action": "BUY"},
                    {"cycle_id": "c4", "net_return_pct": -0.6, "verdict": "GOOD_HOLD", "rule_action": "HOLD"},
                ]
            }
        )
    ]

    cases = mod.select_benchmark_cases(records, cf_events, per_bucket=1)
    assert [c.bucket for c in cases] == [
        "pos_rule_buy",
        "neg_rule_buy",
        "risk_cited_buy",
        "hold_control",
    ]

    def _mock_transport(_url: str, payload: dict, _timeout: int) -> dict:
        prompt = payload["prompt"]
        # Keep c1 and c3 BUYs, veto c2, keep c4 HOLD.
        if "HOLD_TEST" in prompt:
            body = {"symbol": "SPY", "action": "HOLD", "quantity": 0, "confidence": 0.7,
                    "rationale": "quiet", "hold_reason": "no_signal", "override_reason": None}
        else:
            body = {"symbol": "SPY", "action": "BUY", "quantity": 1, "confidence": 0.7,
                    "rationale": "agree", "hold_reason": None, "override_reason": None}
        return {"response": json.dumps(body)}

    rows = []
    for case in cases:
        tag = "HOLD_TEST" if case.bucket in {"neg_rule_buy", "hold_control"} else "BUY_TEST"
        rows.append(
            mod._evaluate_model_decision(
                case=case,
                context={"tag": tag},
                base_url="http://127.0.0.1:11434",
                model="gemma4:e4b",
                think=False,
                instruction=mod.instruction_for_variant("vol-hold-fix"),
                timeout=30,
                keep_alive=None,
                transport=_mock_transport,
            )
        )
    summary = mod.summarize_decision_runs(cases, rows)
    assert summary["valid"] == 4
    assert summary["pos_buy_kept"] == "1/1"
    assert summary["neg_buy_vetoed"] == "1/1"
    assert summary["hold_kept"] == "1/1"
    assert summary["risk_halts"] == 0
    assert summary["net_probe_pct"] == 2.2
    assert summary["excess_vs_rule_pct"] == 1.1


def test_build_context_runs_with_real_hybrid_decision_engine():
    from autopoiesis.config import AgentConfig
    from autopoiesis.models import (
        AccountSnapshot,
        CycleRecord,
        DataSnapshot,
        ExecutionResult,
        GuardianResult,
        TradeDecision,
    )

    mod = _load()
    ts = datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc)
    snapshot = DataSnapshot(
        symbol="SPY",
        timestamp=ts,
        market_open=True,
        last_price=700.0,
        source="alpaca",
        account=AccountSnapshot(
            equity=100_000.0,
            cash=50_000.0,
            buying_power=50_000.0,
            portfolio_value=100_000.0,
            daily_loss=0.0,
        ),
    )
    record = CycleRecord(
        cycle_id="c-ctx-1",
        snapshot=snapshot,
        decision=TradeDecision(
            symbol="SPY",
            action="HOLD",
            quantity=0,
            confidence=0.6,
            rationale="vol_scaled_fraction blocked",
            hold_reason="risk_limit_near",
            rule_action="BUY",
        ),
        guardian=GuardianResult(approved=True, reason="ok"),
        execution=ExecutionResult(
            status="SKIPPED", order_id=None, filled_quantity=0.0, message="hold"
        ),
    )
    case = mod.BenchmarkCase(
        bucket="risk_cited_buy",
        cycle_index=0,
        record=record,
        rule_action="BUY",
        net_return_pct=0.5,
        historical_action="HOLD",
        historical_rationale="vol_scaled_fraction blocked",
    )
    ctx = mod._build_context(
        case,
        records=[record],
        strategies_by_id={},
        config=AgentConfig.documented_defaults(),
    )
    assert ctx["symbol"] == "SPY"
    assert ctx["rule_decision"] == {"action": "BUY", "quantity": 1}
    assert ctx["risk"]["status"] == "ACTIVE"


def test_curriculum_benchmark_runs_against_sandbox_without_mutating_runtime(tmp_path):
    from autopoiesis.config import AgentConfig
    from autopoiesis.models import ReflectionRecord, StrategySpec
    from autopoiesis.reflection_memory import ReflectionMemory
    from autopoiesis.strategy_engine import StrategyLibrary

    mod = _load()
    ReflectionMemory(tmp_path / "reflection.json").save(
        ReflectionRecord(
            summary="50 cycles",
            window_cycles=50,
            submitted_orders=5,
            rejected_orders=0,
            error_count=0,
            generated_at=datetime(2026, 12, 3, tzinfo=timezone.utc),
        )
    )
    (tmp_path / "strategies").mkdir()
    lib = StrategyLibrary(tmp_path / "strategies")
    lib.save(
        StrategySpec(
            strategy_id="hold-baseline",
            name="Baseline",
            kind="HOLD_BASELINE",
            symbols=("SPY",),
            lifecycle="BASELINE",
            max_position_value=5000.0,
            created_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
            rationale="Baseline hold",
        )
    )
    lib.save(
        StrategySpec(
            strategy_id="fixed-size-seed-001",
            name="Fixed Seed",
            kind="FIXED_SIZE",
            symbols=("SPY",),
            lifecycle="PAUSED",
            parameters={"action": "BUY", "quantity": 1, "confidence": 0.6},
            max_position_value=5000.0,
            created_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
            rationale="Seed progression",
        )
    )

    def _mock_curriculum(_ctx: dict) -> str:
        return json.dumps({
            "task_id": "bench-1",
            "task_type": "STRATEGY_SPEC",
            "summary": "Propose XLB rule",
            "rationale": "Open RULE family",
            "parameters": {},
            "strategy_spec": {
                "strategy_id": "rule-aapl-sma60-buysell-001",
                "name": "Rule AAPL SMA60",
                "kind": "RULE",
                "symbols": ["AAPL"],
                "created_at": "2026-12-03T12:00:00Z",
                "rationale": "Test 60-bar SMA rule",
                "parameters": {
                    "signal": "price_vs_sma",
                    "lookback": 60,
                    "threshold_pct": 1.2,
                    "when_above": "SELL",
                    "when_below": "BUY",
                    "quantity": 1,
                    "confidence": 0.7,
                },
                "max_position_value": 5000.0,
            },
        })

    result = mod.run_curriculum_benchmark(
        config=AgentConfig.documented_defaults(),
        model="gemma4:e4b",
        runtime_dir=tmp_path,
        think="high",
        transport=_mock_curriculum,
    )
    assert result["calls"] >= 1
    assert result["strategy_id"] == "rule-aapl-sma60-buysell-001"
    assert result["accepted"] is True, result["reason"]
    assert not list((tmp_path / "strategies").glob("rule-xlb-*"))


def test_curriculum_benchmark_forwards_think_setting(tmp_path, monkeypatch):
    mod = _load()
    captured: dict[str, object] = {}

    monkeypatch.setattr(mod, "ROOT", REPO)
    from autopoiesis import cli as cli_mod
    from autopoiesis.models import ReflectionRecord, StrategySpec
    from autopoiesis.reflection_memory import ReflectionMemory
    from autopoiesis.strategy_engine import StrategyLibrary

    lib = StrategyLibrary(tmp_path / "strategies")
    lib.save(
        StrategySpec(
            strategy_id="hold-base", name="Base", kind="HOLD_BASELINE", symbols=("SPY",),
            lifecycle="BASELINE", parameters={}, max_position_value=5000.0,
            created_at=datetime(2026, 12, 1, tzinfo=timezone.utc), rationale="base",
        )
    )
    ReflectionMemory(tmp_path / "reflection.json").save(
        ReflectionRecord(
            generated_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
            window_cycles=10, submitted_orders=0, rejected_orders=0, error_count=0,
            guardian_rejections={}, summary="s", strategy_metrics={}, strategy_scores={},
        )
    )

    def fake_transport(cfg):
        captured["llm_think"] = cfg.llm_think
        return lambda _ctx: json.dumps({"task_id": "t", "task_type": "NOOP", "summary": "noop", "rationale": "none"})

    monkeypatch.setattr(cli_mod, "_ollama_curriculum_transport", fake_transport)
    from autopoiesis.config import AgentConfig

    mod.run_curriculum_benchmark(
        config=AgentConfig.documented_defaults(),
        model="gemma4:e4b",
        runtime_dir=tmp_path,
        think="medium",
    )
    assert captured["llm_think"] == "medium"

