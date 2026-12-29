"""The rehearsal: a SIMULATED broker and clock, a SYNTHETIC account. Evidence about the program, never about returns."""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import rehearse as r


@pytest.fixture
def account(tmp_path):
    return r.pretend(tmp_path)


def _hold(name, tmp_path, account):
    day, env = account
    with r.simulated():
        return r._hold((name, day, tmp_path, env))[1]


@pytest.mark.parametrize("name", ["orders fill just after the cash was read", "one order taken, its answer lost", "no day-start equity until 11:00"])
def test_the_daemon_passes(name, tmp_path, account):
    assert _hold(name, tmp_path, account) == []


def test_a_buy_sent_with_cash_that_is_already_spent_is_caught(tmp_path, account, monkeypatch):
    """The defect of 2026-12-28 put back: resting orders read after the cash."""
    from autopoiesis.data_gateway import AlpacaDataGateway

    real = AlpacaDataGateway.snapshot

    def late(self, symbol):
        first = real(self, symbol)
        return first.model_copy(update={"open_orders": self._fetch_open_orders()})

    monkeypatch.setattr(AlpacaDataGateway, "snapshot", late)
    assert any("cash" in p for p in _hold("orders fill just after the cash was read", tmp_path, account))


def test_slow_work_counts_as_time(tmp_path, account, monkeypatch):
    """Maintenance that works for 2 s on a machine 1,000 times slower must be seen as over half an hour without trading."""
    import time

    from autopoiesis.daemon import AgentDaemon

    day, env = account
    real = AgentDaemon._reflect

    def busy(self, *args, **kwargs):
        until = time.process_time() + 2
        while time.process_time() < until:
            pass
        return real(self, *args, **kwargs)

    monkeypatch.setattr(AgentDaemon, "_reflect", busy)
    folder = r.workspace(tmp_path, history=False)
    with r.simulated():
        found = r.problems(r.run("slow", folder, env, day.market, day.first, day.first.replace(hour=12), slow=1000))
    assert any("without a trading round" in p or "no heartbeat" in p for p in found)


def test_nothing_reaches_the_network_and_the_clock_is_put_back():
    import socket

    before = dt.datetime.now(dt.timezone.utc)
    with r.simulated(), pytest.raises(OSError, match="network is off"):
        socket.create_connection(("example.invalid", 443))
    from autopoiesis import daemon

    assert daemon.datetime is dt.datetime and daemon.datetime.now(dt.timezone.utc) >= before


def test_nothing_secret_is_taken_from_the_settings(tmp_path):
    (tmp_path / "env").write_text("ALPACA_API_KEY=k\nexport AUTOPOIESIS_MODE='paper'\nAUTOPOIESIS_SEC_CONTACT=c\nAUTOPOIESIS_X_TOKEN=t\n")
    assert r.settings(tmp_path / "env") == {"AUTOPOIESIS_MODE": "paper"}


def test_a_changed_file_needs_a_new_rehearsal(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "docs" / "evidence").mkdir(parents=True)
    (tmp_path / "src" / "a.py").write_text("x = 1\n")
    ledger = tmp_path / "docs" / "evidence" / "rehearsals.jsonl"
    assert "never rehearsed" in r.missing_rehearsal(tmp_path)
    ledger.write_text(json.dumps({"code": r.code_digest(tmp_path), "failed": ["calm day"]}) + "\n")
    assert "failed: calm day" in r.missing_rehearsal(tmp_path)
    with ledger.open("a") as f:
        f.write(json.dumps({"code": r.code_digest(tmp_path), "failed": []}) + "\n")
    assert r.missing_rehearsal(tmp_path) is None
    (tmp_path / "src" / "a.py").write_text("x = 2\n")
    assert "never rehearsed" in r.missing_rehearsal(tmp_path)


def test_every_outside_fault_is_reported_and_research_matches_live():
    assert [k for k, v in {**r.outside_data(), **r.one_calculation(weeks=3)}.items() if v] == []


def test_a_real_day_is_compared_order_by_order():
    from types import SimpleNamespace as N

    at = dt.datetime(2026, 12, 28, 9, 40, tzinfo=r.NY)
    day = r.Day(N(), [(at, "VTI", "buy", 45.0), (at, "OLD", "sell", 5.0)], at, at, 1, 1000.0, {"VTI": 45.0})
    order = N(symbol="VTI", side="buy", qty=50.0, submitted_at=at + dt.timedelta(minutes=40))
    wrong, notes = r.compare(day, N(broker=N(orders=[order], held={"VTI": 50.0}, cash=1000.0)))
    assert [w.split(":")[0] for w in wrong] == ["sell OLD", "buy VTI", "VTI at the close"] and len(notes) == 1
