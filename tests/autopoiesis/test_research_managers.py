"""Managers' holdings: what is counted, from when it is known, and the one look at a registered signal. All data here are SYNTHETIC."""

import json
import types
import zipfile
from datetime import date, timedelta

import numpy as np
import pytest

import fetch_managers as f
import rounds as r
from autopoiesis.research import breadth, own_alpha

Q1, Q2 = date(2022, 3, 31), date(2022, 6, 30)


def _set(path, reports, lines):
    """`reports`: number, filed, kind, manager, quarter end. `lines`: number, security number, shares, unit, option."""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("X/SUBMISSION.tsv", "\n".join("\t".join(x) for x in [("ACCESSION_NUMBER", "FILING_DATE", "SUBMISSIONTYPE", "CIK", "PERIODOFREPORT"), *reports]))
        z.writestr("X/INFOTABLE.tsv", "\n".join("\t".join(x) for x in [("ACCESSION_NUMBER", "CUSIP", "SSHPRNAMT", "SSHPRNAMTTYPE", "PUTCALL"), *lines]))
    return path


def test_only_shares_in_first_reports_filed_in_time_count(tmp_path):
    reports = [("a", "16-MAY-2022", "13F-HR", "1", "31-MAR-2022"), ("b", "20-MAY-2022", "13F-HR", "2", "31-MAR-2022"),
               ("c", "10-MAY-2022", "13F-HR/A", "3", "31-MAR-2022"), ("d", "10-MAY-2022", "13F-HR", "4", "31-MAR-2022")]
    lines = [("a", "37833100", "5", "SH", ""), ("a", "111111111", "5", "SH", "Call"), ("a", "222222222", "5", "PRN", ""), ("a", "333333333", "0", "SH", ""),
             ("b", "444444444", "5", "SH", ""), ("c", "555555555", "5", "SH", ""), ("d", "666666666", "5", "SH", "Put")]
    assert f.read_set(_set(tmp_path / "x.zip", reports, lines)) == {Q1: {"1": {"037833100"}}}  # two days late, amended, nothing but an option


@pytest.mark.parametrize(("name", "month"), [("2023q4_form13f.zip", 202312), ("01dec2024-28feb2025_form13f.zip", 202502)])
def test_the_last_month_of_a_set(name, month):
    assert f.last_month(name) == month
    with pytest.raises(SystemExit):
        f.last_month("form13f.zip")


def test_the_change_counts_managers_of_both_quarters_and_survives_a_new_number():
    before = {str(i): {"OLD"} | ({"B"} if i < 30 else set()) for i in range(40)}
    now = {str(i): {"NEW"} | ({"B"} if i < 20 else set()) for i in range(40)} | {"late": {"B"}}
    known = Q2 + timedelta(f.KNOWN)
    names = {"OLD": [(date(2022, 4, 1), "AAA")], "NEW": [(date(2022, 6, 1), "AAA")], "B": [(date(2022, 4, 1), "BB"), (known, "LATER")]}
    got = f.changes({Q1: before, Q2: now}, names)
    assert got == {"AAA": [(known.isoformat(), 0.0, 40)], "BB": [(known.isoformat(), -0.25, 20)]}      # not the ticker it gets on the day itself
    assert f.changes({Q1: before, date(2022, 9, 30): now}, names) == {}                                 # a quarter is missing between them


def _panel(sessions=700, names=60):
    rng = np.random.default_rng(3)
    days = [d for i in range(sessions * 2) if (d := date(2021, 1, 4) + timedelta(days=i)).weekday() < 5][:sessions]
    close = 50 * np.cumprod(1 + np.outer(rng.normal(0, 0.01, sessions), rng.uniform(0.5, 1.5, names)) + rng.normal(0, 0.015, (sessions, names)), axis=0)
    return breadth.Panel(days, [f"S{i:02d}" for i in range(names)], close, close * 1.01, close * 0.99, close, rng.uniform(1e6, 2e6, close.shape), price_floor=close)


def test_it_is_read_after_the_day_it_is_known_and_a_release_does_not_hide_it():
    p = _panel()
    breadth.attach_filings(p, {"S03": [(p.calendar[300].isoformat(), {"holders_change": 0.5}), (p.calendar[360].isoformat(), {"holders_change": -0.5})]}, "holdings")
    breadth.attach_filings(p, {"S03": [(p.calendar[310].isoformat(), {"releases_learned": 1.0})]}, "releases")
    value = lambda u: breadth.FIELDS["holders_change"][0](p, u, 252, np.array([3]))[0]  # noqa: E731
    assert np.isnan(value(300)) and value(301) == value(320) == value(360) == 0.5 and value(361) == -0.5
    assert p.filings == {}


def test_it_is_on_the_table_only_when_asked_for():
    plain, _ = own_alpha.every_signal([])
    more, _ = own_alpha.every_signal([], ("holders_change",))
    named = [s["terms"][0]["field"] for s in more]
    assert len(more) == len(plain) + 1 and "holders_change" in named and "holders_change" not in [s["terms"][0]["field"] for s in plain]


def test_a_registered_signal_is_rehearsed_freely_and_looked_at_once(tmp_path, monkeypatch, capsys):
    p = _panel(1000)
    rng = np.random.default_rng(5)
    breadth.attach_filings(p, {s: [(p.calendar[i].isoformat(), {"holders_change": float(rng.normal())}) for i in range(200, 1000, 63)] for s in p.symbols}, "holdings")
    table = r.learner.Table(p, 270, 990, [], 2, also=("holders_change",))
    monkeypatch.setattr(r, "PERIODS", ("dev",))
    monkeypatch.setattr(r, "load", lambda *a: (table, 270))
    monkeypatch.setattr(r, "published_signals", list)
    spec = {"family": "x", "level": "0.05", "judged_from": p.calendar[300].isoformat(), "setting": '{"also": ["holders_change"]}',
            "signal": json.dumps({"terms": [{"field": "holders_change", "window": 252, "sign": 1}]})}
    monkeypatch.setattr(r, "prereg", types.SimpleNamespace(load_spec=lambda path: spec, load_verified_spec=lambda path, registry: (spec, "abc", {})))
    book = tmp_path / "looks.jsonl"
    assert r.signal(tmp_path, tmp_path / "h.spec", None, 2, book, trial_worlds=2) == 0
    assert not book.exists() and "SYNTHETIC 4%" in capsys.readouterr().out
    monkeypatch.setattr(r, "LOOK_WORLDS", 2)
    monkeypatch.setattr(r.learner, "passes", lambda *a: False)
    with pytest.raises(SystemExit, match="not looked at: 0%"):  # a blind test does not cost a look
        r.signal(tmp_path, tmp_path / "h.spec", None, 2, book)
    assert not book.exists()
    monkeypatch.setattr(r, "GOALS", tmp_path / "goals.json")
    (tmp_path / "goals.json").write_text('{"small": [{"metric": "found", "bar": 0}, {"metric": "false_passes", "bar": 1}]}')
    assert r.signal(tmp_path, tmp_path / "h.spec", None, 2, book) == 0
    rows = [json.loads(x) for x in book.read_text().splitlines()]
    assert rows[0]["verdict"] == "OPENED" and rows[1]["verdict"] in ("PASS", "NO") and rows[1]["spec_sha256"] == "abc"
    with pytest.raises(SystemExit, match="not looked at twice"):
        r.signal(tmp_path, tmp_path / "h.spec", None, 2, book)
