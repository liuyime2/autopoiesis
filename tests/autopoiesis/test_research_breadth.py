"""The neutral all-member signal test: no look-ahead, common risk really removed, windows opened once."""
from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

from autopoiesis.research import breadth, prereg

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import signal_breadth as tool


def _panel(sessions=620, names=80, seed=1, drift=None, market_vol=0.01):
    """SYNTHETIC prices: a market factor with varied betas plus noise."""
    rng = np.random.default_rng(seed)
    m = rng.normal(0, market_vol, sessions)
    beta = rng.uniform(0.3, 1.8, names)
    r = np.outer(m, beta) + rng.normal(0, 0.015, (sessions, names)) + (0 if drift is None else drift)
    close = 50 * np.cumprod(1 + r, axis=0)
    volume = rng.uniform(1e6, 2e6, (sessions, names))
    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(sessions)]
    return breadth.Panel(days, [f"S{i:03d}" for i in range(names)], close * 0.999, close * 1.01, close * 0.99,
                         close, volume, price_floor=close)


SUM = {"combine": "sum", "terms": [{"field": f, "window": 63, "sign": 1} for f in ("idio_return", "volatility", "near_high")]}


@pytest.mark.parametrize("name", sorted(breadth.FIELDS))
def test_no_field_reads_the_session_it_is_formed_on_or_later(name):
    a, b = _panel(), _panel()
    events = {s: ["2021-03-01", "2021-04-20"] for s in a.symbols}
    u = 480
    for x in (b.open, b.high, b.low, b.close, b.volume):
        x[u:] *= 3.0
    b = breadth.Panel(b.calendar, b.symbols, b.open, b.high, b.low, b.close, b.volume, price_floor=b.close)
    for p in (a, b):
        breadth.attach_events(p, events)
    cols = breadth.eligible(a, u)
    assert (cols == breadth.eligible(b, u)).all()
    fn = breadth.FIELDS[name][0]
    np.testing.assert_allclose(fn(a, u, 63, cols), fn(b, u, 63, cols))
    np.testing.assert_allclose(breadth.exposures(a, u, cols), breadth.exposures(b, u, cols))


def test_a_position_waits_a_full_session_after_the_last_bar_read():
    a = _panel()
    start, end = 400, 405
    shifted = a.close.copy()
    shifted[start - breadth.DELAY:start] *= 1.5  # the session between the read and the first return
    b = breadth.Panel(a.calendar, a.symbols, a.open, a.high, a.low, shifted, a.volume, price_floor=shifted)
    seen = []
    for p in (a, b):
        breadth.run(p, lambda q, u, c: seen.append(breadth.score(q, SUM, u, c)) or seen[-1], start, end)
    np.testing.assert_allclose(seen[0], seen[1])


def test_neutral_weights_carry_no_dollar_or_beta_exposure():
    p = _panel()
    cols = breadth.eligible(p, 500)
    basis = breadth.exposures(p, 500, cols)
    w = breadth.neutral_weights(np.random.default_rng(3).standard_normal(len(cols)), basis)
    assert abs(w.sum()) < 1e-10 and np.abs(basis.T @ w).max() < 1e-10
    assert np.abs(w).sum() == pytest.approx(1.0)
    assert not breadth.neutral_weights(np.zeros(len(cols)), basis).any()


def test_a_planted_edge_is_found_and_no_edge_mostly_is_not():
    rates = breadth.calibrate(_panel(sessions=900), 300, 900, edges=(0, 60), paths=40, seed=5)
    assert rates["0"] <= 0.15 and rates["60"] >= 0.9


def test_the_minimum_price_reads_the_raw_close():
    p = _panel()
    raw = p.price_floor.copy()
    raw[:, 0] = 2.0
    q = breadth.Panel(p.calendar, p.symbols, p.open, p.high, p.low, p.close, p.volume, price_floor=raw)
    assert 0 in p.members(400) and 0 not in q.members(400)


def test_a_volume_shock_is_dated_from_the_tape():
    p = _panel()
    p.volume[450, 4] *= 10
    out = breadth.FIELDS["volume_shock_return"][0](p, 480, 5, np.arange(8))
    assert np.isfinite(out[4]) and np.isnan(np.delete(out, 4)).all()
    want = (p.returns[450:452, 4] - p.market[450:452]).sum() / breadth._vol(p, 480, np.array([4]))[0]
    assert out[4] == pytest.approx(want)
    assert np.isnan(breadth.FIELDS["volume_shock_return"][0](p, 451, 5, np.array([4]))[0])  # next session unknown


def test_an_event_on_a_closed_day_moves_to_the_next_session():
    p = _panel()
    p.calendar = [d for d in p.calendar if d.weekday() < 5]
    breadth.attach_events(p, {"S000": ["2020-02-01"]})  # a Saturday
    assert p.calendar[p.events["S000"][0]] == date(2020, 2, 3)


@pytest.mark.parametrize("bad", [
    {"terms": []}, {"terms": [{"field": "__import__", "window": 21, "sign": 1}]},
    {"terms": [{"field": "return", "window": 7, "sign": 1}]}, {"terms": [{"field": "return", "window": 21, "sign": 2}]},
    {"terms": [{"field": "return", "window": 21, "sign": 1}] * 2}, {"terms": [{"field": "return", "window": 21, "sign": 1}], "code": "x"},
    {"combine": "product", "terms": [{"field": "return", "window": 21, "sign": 1}]},
])
def test_a_signal_outside_the_whitelist_is_refused(bad):
    with pytest.raises(ValueError):
        breadth.parse_signal(bad)


def test_the_tail_probability_matches_a_table():
    assert breadth._student_sf(2.0096, 49) == pytest.approx(0.025, abs=1e-4)
    assert breadth._student_sf(-1.6766, 49) == pytest.approx(0.95, abs=1e-4)


def test_confirmation_needs_a_pass_and_opens_once(tmp_path, monkeypatch):
    spec = tmp_path / "s.spec"
    spec.write_text("hypothesis: h\nfamily: f\ninstrument: i\nwindow_start_utc: 2021-08-02T00:00:00Z\n"
                    "window_end_utc: 2025-10-31T00:00:00Z\nrule: r\nprimary_metric: m\nexpected_trades: 1\n"
                    'trials_in_family: 1\nsignal: {"terms": [{"field": "idio_return", "window": 21, "sign": -1}]}\n')
    ledger, registry = tmp_path / "l.jsonl", tmp_path / "reg"
    base = ["--spec", str(spec), "--registry", str(registry), "--ledger", str(ledger)]
    with pytest.raises(ValueError, match="unverified"):
        tool.main(["--phase", "dev", *base])
    prereg.register(spec, registry)
    monkeypatch.setattr(tool, "load", lambda phase, replay: pytest.fail("a return was read"))
    with pytest.raises(SystemExit, match="nothing to confirm"):
        tool.main(["--phase", "confirm", *base])
    ledger.write_text(json.dumps({"spec_sha256": prereg.spec_hash(spec), "phase": "dev", "verdict": "PASS"}) + "\n")

    def crash(phase, replay):
        raise RuntimeError("crash")

    monkeypatch.setattr(tool, "load", crash)
    with pytest.raises(RuntimeError):
        tool.main(["--phase", "confirm", *base])
    with pytest.raises(SystemExit, match="not read twice"):
        tool.main(["--phase", "confirm", *base])


def test_what_is_filed_goes_to_the_company_that_held_the_ticker_that_day():
    """Healthpeak was PEAK and became DOC on 2024-03-01; until then DOC was another company."""
    spans = {"DOC": {"first": "2020-07-27", "last": "2025-10-31"}, "DOC@2024-01": {"first": "2020-07-27", "last": "2024-02-29"}}
    held = {"2023-07": {"PEAK": "DOC", "DOC": "DOC@2024-01"}, "2024-01": {"PEAK": "DOC", "DOC": "DOC@2024-01"}, "2024-07": {"DOC": "DOC"}}
    who = breadth.Holders.read({"held": held, "symbols": spans})
    assert [who("PEAK", "2023-08-01"), who("DOC", "2023-11-01"), who("DOC", "2024-04-25"), who("DOC", "2024-02-20"), who("DOC", "2025-10-24")] == [
        "DOC", "DOC@2024-01", "DOC", "DOC@2024-01", "DOC"]
    assert who("NVDA", "2024-01-01") == "NVDA" and breadth.Holders()("PEAK", "2024-01-01") == "PEAK"
    p = _panel()
    a = p.symbols[3]
    p.holder = breadth.Holders.read({"held": {"2020-01": {"OLD": a}}, "symbols": {a: {"first": "2000-01-01", "last": "2030-01-01"}}})
    days = [p.calendar[i].isoformat() for i in (300, 320)]
    breadth.attach_filings(p, {a: [(days[1], {"cash_profit": 0.2})], "OLD": [(days[0], {"cash_profit": 0.1})]})
    assert p.filings[a] == [(300, {"cash_profit": 0.1}), (320, {"cash_profit": 0.2})]
