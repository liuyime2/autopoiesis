"""The daily validation report's summary of one New York trading day."""

from __future__ import annotations

import sys
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import daily_report


def _cycle(hour_utc, action="HOLD", rule=None, reason=None, status="SKIPPED", source="llm",
           day=7, guardian="approved", rationale="", intervention=None):
    return SimpleNamespace(
        snapshot=SimpleNamespace(timestamp=datetime(2026, 10, day, hour_utc, tzinfo=timezone.utc), symbol="SPY"),
        decision=SimpleNamespace(action=action, rule_action=rule, override_reason=reason,
                                 decision_source=source, rationale=rationale),
        execution=SimpleNamespace(status=status),
        guardian=SimpleNamespace(reason=guardian),
        error=None,
        intervention=intervention,
    )


def test_an_intervention_is_not_counted_as_the_model_choosing_to_hold():
    """A refused addition and a chosen hold look identical in `decision` alone.

    Measured 2026-10-20: 33 cycles carried a HOLD whose rationale was the accumulation gate's, and
    nothing in the record said the model had proposed a BUY. The report must count those separately,
    or its decision table is a table of the system's output attributed to the model.
    """
    records = [
        _cycle(13, day=7),
        _cycle(14, day=7, intervention=SimpleNamespace(
            original_action="BUY", reason="the strategy has not passed the screen")),
    ]

    summary = daily_report.day_summary(records, date(2026, 10, 7))

    assert len(summary["interventions"]) == 1
    text = daily_report.render(date(2026, 10, 7), summary, [], "unproven")
    assert "intervened   1 decision" in text
    assert "BUY -> HOLD" in text


def test_a_day_is_the_new_york_session_and_overrides_carry_their_reason():
    records = [
        _cycle(13, day=7),                        # 09:00 New York, Oct 7
        _cycle(14, rule="BUY", reason="no room"),  # 10:00 an override
        _cycle(19, action="SHORT", rule="SHORT", status="SHADOWED",
               guardian="the account holds 6 SPY long"),
        _cycle(2, day=8),                         # 22:00 New York on Oct 7
        _cycle(14, day=8),                        # the next day
    ]
    summary = daily_report.day_summary(records, date(2026, 10, 7))
    assert summary["cycles"] == 4
    assert (summary["first"], summary["last"]) == ("09:00", "22:00")
    assert summary["paired"] == 2
    assert summary["overrides"] == [("10:00", "BUY", "HOLD", "no room")]
    assert summary["shorts"] == [("15:00", "SHORT", "the account holds 6 SPY long", "SHADOWED")]


def test_a_day_with_no_cycles_says_so():
    summary = daily_report.day_summary([], date(2026, 10, 8))
    text = daily_report.render(date(2026, 10, 8), summary, [], "NOT MEASURABLE")
    assert "NO CYCLES today" in text




def test_decisions_that_cite_the_risk_block_are_counted_and_the_trades_among_them():
    records = [
        _cycle(14, action="BUY", rationale="risk is ACTIVE with vol_scaled_fraction 0.65 supporting a small add"),
        _cycle(15, action="HOLD", rationale="vol_scaled_fraction is 1.0 so no size reduction is warranted"),
        _cycle(16, action="BUY", rationale="the rule says BUY and the position cap leaves room"),
    ]
    summary = daily_report.day_summary(records, date(2026, 10, 7))
    assert (summary["risk_cited"], summary["risk_cited_trades"]) == (2, 1)
    assert "cite it in their reasons" in daily_report.render(date(2026, 10, 7), summary, [], "x")


def test_a_system_abstention_is_not_counted_as_the_model_overruling_the_rule():
    """Measured 2026-10-21: 62 departures, 26 of them with no reason because the system made them.

    The accumulation gate writes `selection_unavailable: ... has not passed the screen` and the
    in-flight guard writes `skip: an identical order ...`. Counting those as the model's departures
    charged the system's refusals to the model - the same collapse the record fixed and the doctor
    now excludes.
    """
    records = [
        _cycle(13, day=7, action="HOLD", rule="BUY", reason="volatility too high"),
        _cycle(14, day=7, action="HOLD", rule="BUY", reason=""),
        _cycle(15, day=7, action="HOLD", rule="SELL", reason="",
               intervention=SimpleNamespace(original_action="BUY", reason="not passed the screen")),
    ]

    summary = daily_report.day_summary(records, date(2026, 10, 7))

    assert len(summary["overrides"]) == 1, summary["overrides"]
    assert len(summary["abstentions"]) == 2, summary["abstentions"]
    text = daily_report.render(date(2026, 10, 7), summary, [], "unproven")
    assert "1 departure(s) from the rule by the model, with a reason" in text
    assert "2 difference(s) the system produced" in text


def test_main_passes_covered_window_and_config_to_benchmark(tmp_path, monkeypatch):
    """Live 2026-12-09..15: main() must compute `covered` >= 60 days instead of defaulting False."""
    from datetime import timedelta

    import benchmark
    from autopoiesis import config as config_mod
    from autopoiesis import doctor as doctor_mod
    from autopoiesis import journal as journal_mod

    fake_cfg = SimpleNamespace(journal_path=tmp_path / "journal.jsonl")
    base = datetime(2026, 9, 1, 14, tzinfo=timezone.utc)
    fake_records = [
        SimpleNamespace(
            snapshot=SimpleNamespace(timestamp=base + timedelta(days=i), symbol="SPY"),
            decision=SimpleNamespace(action="HOLD", rule_action=None, override_reason=None,
                                     decision_source="llm", rationale=""),
            execution=SimpleNamespace(status="SKIPPED"),
            guardian=SimpleNamespace(reason="approved"),
            error=None,
            intervention=None,
        )
        for i in range(62)
    ]
    captured: dict[str, object] = {}

    monkeypatch.setattr(config_mod.AgentConfig, "from_env", classmethod(lambda cls: fake_cfg))
    monkeypatch.setattr(journal_mod.JsonlJournal, "read_all", lambda self: fake_records)
    monkeypatch.setattr(doctor_mod, "run_doctor", lambda cfg, skip_broker=True: SimpleNamespace(checks=[]))
    monkeypatch.setattr(benchmark, "_agent_level", lambda cfg=None: (captured.setdefault("cfg", cfg), {"comparison_status": "MEASURED", "excess": 5.0, "return_pct": 2.0, "spy_pct": -3.0, "capital": 100000.0, "window": "62 days"})[1])

    def fake_headline(report, agent, *, covered=False):
        captured["covered"] = covered
        return ("MEASURED: covered", 0)

    monkeypatch.setattr(benchmark, "_headline", fake_headline)
    monkeypatch.setattr(sys, "argv", ["daily_report.py", "--date", "2026-12-15"])

    assert daily_report.main() == 0
    assert captured["cfg"] is fake_cfg
    assert captured["covered"] is True
    assert "MEASURED: covered" in (tmp_path / "reports" / "2026-12-15.txt").read_text(encoding="utf-8")
