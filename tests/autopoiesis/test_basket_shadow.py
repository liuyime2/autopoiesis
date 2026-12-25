"""The v7/v8 cost comparison. All series here are synthetic and labelled so."""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import basket_shadow as bs
from autopoiesis.research import prereg, xsection


def test_a_holiday_monday_moves_the_target_to_the_next_session():
    sessions = [date(2027, 1, 14), date(2027, 1, 15), date(2027, 1, 19), date(2027, 1, 20), date(2027, 1, 25)]
    assert bs.week_starts(sessions) == [date(2027, 1, 14), date(2027, 1, 19), date(2027, 1, 25)]


def test_both_sides_of_a_replacement_pay():
    one_way = bs.replaced(["A", "B", "C", "D"], ["A", "B", "C", "E"])
    assert one_way == 0.25
    assert bs.weekly_cost_pct(one_way, 8.0) == pytest.approx(0.04), "a quarter sold and a quarter bought at 8 bps"


def test_no_verdict_before_twelve_weeks_and_the_registered_bar_after():
    v7, v8 = [0.060, 0.066] * 6, [0.008, 0.006] * 6
    assert bs.judge(v7[:11], v8[:11])["verdict"] == "NOT YET MEASURABLE"
    assert bs.judge([], [])["verdict"] == "NOT YET MEASURABLE"
    assert bs.judge(v7, v8)["verdict"] == "SHOWN"
    assert bs.judge([x - 0.03 for x in v7], v8)["verdict"] == "NOT SHOWN", "a saving under 1.5%/yr is not enough"


def test_the_spec_is_complete_and_the_window_can_hold_twelve_weeks():
    spec = prereg.load_spec(bs.SPEC)
    assert set(prereg.REQUIRED_FIELDS) <= set(spec)
    opens, closes = (date.fromisoformat(spec[k][:10]) for k in ("window_start_utc", "window_end_utc"))
    assert (closes - opens) >= timedelta(weeks=bs.MIN_WEEKS)


def test_the_arms_differ_only_in_reversal_weight_and_buffer():
    assert xsection.REVERSAL_WEIGHT[bs.ARMS["v7"][0]] == 0.5
    assert xsection.REVERSAL_WEIGHT[bs.ARMS["v8"][0]] == 0.125
    assert (bs.ARMS["v7"][1], bs.ARMS["v8"][1]) == (1.5, 3.0)
