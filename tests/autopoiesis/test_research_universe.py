"""Point-in-time universe membership and the asset filter. All data here is synthetic."""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from autopoiesis.replay import ReplayBar
from autopoiesis.research.universe import members_at

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import fetch_universe_bars as fetch

START = date(2024, 1, 1)


def _bars(days: int, close: float, volume: float, start: date = START) -> list[ReplayBar]:
    out = []
    for i in range(days):
        stamp = datetime.combine(start + timedelta(days=i), datetime.min.time(), tzinfo=timezone.utc)
        out.append(ReplayBar(timestamp=stamp, open=close, high=close, low=close, close=close, volume=volume))
    return out


def test_the_filter_keeps_listed_well_formed_equities_and_drops_reused_tickers():
    active = [
        {"symbol": "AAA", "class": "us_equity", "exchange": "NYSE", "name": "A"},
        {"symbol": "BBB", "class": "us_equity", "exchange": "ARCA", "name": "B fund"},
        {"symbol": "BTC/USD", "class": "crypto", "exchange": "CRYPTO"},
    ]
    inactive = [
        {"symbol": "AAA", "class": "us_equity", "exchange": "NYSE", "name": "an older A"},
        {"symbol": "DEAD", "class": "us_equity", "exchange": "NASDAQ", "name": "failed"},
        {"symbol": "0029900E0", "class": "us_equity", "exchange": "NASDAQ"},
        {"symbol": "PINK", "class": "us_equity", "exchange": "OTC"},
    ]
    kept, dropped = fetch.select_assets(active, inactive)
    assert [(a["symbol"], a["status"]) for a in kept] == [("AAA", "active"), ("DEAD", "inactive")]
    assert dropped["inactive: ticker reused by an active listing"] == 1
    assert dropped["inactive: ticker not well formed"] == 1
    assert dropped["active: not a listed exchange"] == 1 and dropped["inactive: not a listed exchange"] == 1
    assert dropped["active: not us_equity"] == 1


def test_membership_never_reads_a_bar_on_or_after_the_day():
    day = START + timedelta(days=200)
    panel = {"AAA": _bars(300, 10.0, 1_000), "BBB": _bars(300, 10.0, 2_000)}
    assert members_at(day, panel, top_n=1) == ["BBB"]
    # Make AAA enormous from `day` on: a member list that looked ahead would change.
    for i, bar in enumerate(panel["AAA"]):
        if bar.timestamp.date() >= day:
            panel["AAA"][i] = ReplayBar(timestamp=bar.timestamp, open=10, high=10, low=10, close=10, volume=1e12)
    assert members_at(day, panel, top_n=1) == ["BBB"]


def test_a_name_whose_data_ended_stops_being_a_member():
    panel = {"LIVE": _bars(300, 10.0, 1_000), "GONE": _bars(150, 10.0, 9_000)}
    assert members_at(START + timedelta(days=149), panel, top_n=2) == ["GONE", "LIVE"]
    assert members_at(START + timedelta(days=200), panel, top_n=2) == ["LIVE"]


def test_short_history_and_low_price_are_excluded_and_ties_are_deterministic():
    day = START + timedelta(days=200)
    panel = {"NEW": _bars(60, 50.0, 1e9, start=day - timedelta(days=60)),
             "PENNY": _bars(300, 1.0, 1e9), "XB": _bars(300, 10.0, 100), "XA": _bars(300, 10.0, 100)}
    assert members_at(day, panel, top_n=5) == ["XA", "XB"]


def test_the_set_digest_depends_only_on_the_fingerprints():
    a = {"X": {"fingerprint": "1", "bars": 3}, "Y": {"fingerprint": "2", "bars": 4}}
    b = {"Y": {"fingerprint": "2", "bars": 9}, "X": {"fingerprint": "1", "bars": 0}}
    assert fetch.set_digest(a) == fetch.set_digest(b)
    assert fetch.set_digest(a) != fetch.set_digest({"X": {"fingerprint": "1"}})


def test_only_the_rate_limit_is_retried_and_it_still_fails_when_it_lasts():
    class Client:
        def __init__(self, errors):
            self.errors = list(errors)

        def get_bars(self, *a, **k):
            if self.errors:
                raise RuntimeError(self.errors.pop(0))
            return type("R", (), {"df": "frame"})()

    slept = []
    assert fetch.get_bars_with_backoff(Client(["too many requests"]), ["X"], "s", "e", sleep=slept.append) == "frame"
    assert slept == [60.0]
    import pytest
    with pytest.raises(RuntimeError, match="invalid symbol"):
        fetch.get_bars_with_backoff(Client(["invalid symbol: X"]), ["X"], "s", "e", sleep=slept.append)
    with pytest.raises(RuntimeError, match="too many"):
        fetch.get_bars_with_backoff(Client(["too many requests"] * 5), ["X"], "s", "e", sleep=lambda s: None)


def test_acquirees_come_from_mergers_only_and_follow_the_page_token():
    pages = {
        None: {"corporate_actions": {"cash_mergers": [{"acquiree_symbol": "ATVI", "effective_date": "2023-10-13"}],
                                     "name_changes": [{"old_symbol": "FB", "new_symbol": "META"}]},
               "next_page_token": "p2"},
        "p2": {"corporate_actions": {"stock_mergers": [{"acquiree_symbol": "PXD", "effective_date": "2024-05-03"},
                                                       {"acquiree_symbol": "123CVR456"}]},
               "next_page_token": None},
    }

    class Client:
        def data_get(self, path, query, api_version):
            assert path == "/corporate-actions" and api_version == "v1beta1"
            assert "name_change" not in query["types"]
            return pages[query.get("page_token")]

    assert fetch.acquired_symbols(Client(), "2023-01-01", "2023-12-31") == {"ATVI": "2023-10-13", "PXD": "2024-05-03"}


def test_an_acquiree_is_added_once_and_a_reused_ticker_is_dropped():
    from collections import Counter

    listed = [{"symbol": "CERN", "status": "inactive"}, {"symbol": "MSFT", "status": "active"}]
    dropped: Counter = Counter()
    # QQQ is held by an active listing that the exchange filter left out of `listed`.
    out, added, already = fetch.add_acquirees(listed, {"CERN": "2022-06-08", "ATVI": "2023-10-13",
                                                       "MSFT": "x", "QQQ": "y"}, {"MSFT", "QQQ"}, dropped)
    assert [a["symbol"] for a in out] == ["ATVI", "CERN", "MSFT"]
    assert (added, already) == (1, 2)
    assert next(a for a in out if a["symbol"] == "ATVI")["status"] == "acquired"
    assert dropped["acquired: ticker reused by an active listing"] == 1


# Synthetic excerpts in the two Nasdaq Trader directory layouts (column order differs by file).
NASDAQ_DIR = """Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares
AAPL|Apple Inc. Common Stock|Q|N|N|100|N|N
MUU|Direxion Daily MU Bull 2X ETF|G|N|N|100|Y|N
ZETFT|A test ETF|G|Y|N|100|Y|N
File Creation Time: 1124202621:32|||||||
"""
OTHER_DIR = """ACT Symbol|Security Name|Exchange|CQS Symbol|ETF|Round Lot Size|Test Issue|NASDAQ Symbol
BRK.B|Berkshire Hathaway Inc. New Common Stock|N|BRK.B|N|40|N|BRK.B
GLD|SPDR Gold Shares|P|GLD|Y|100|N|GLD
File Creation Time: 1124202621:32||||||
"""


def test_etp_symbols_reads_both_layouts_by_header_and_skips_test_issues():
    import pytest

    assert fetch.etp_symbols(NASDAQ_DIR, OTHER_DIR) == {"MUU", "GLD"}
    with pytest.raises(ValueError):
        fetch.etp_symbols("Symbol|Name\nAAA|x\n")


def test_the_etp_filter_drops_active_products_only_and_is_off_by_default():
    active = [{"symbol": s, "class": "us_equity", "exchange": "NASDAQ", "name": s} for s in ("AAPL", "MUU")]
    inactive = [{"symbol": "OLDE", "class": "us_equity", "exchange": "NYSE", "name": "gone"}]
    default, dropped_default = fetch.select_assets(active, inactive)
    assert [a["symbol"] for a in default] == ["AAPL", "MUU", "OLDE"]
    assert fetch.ETP_DROP not in dropped_default
    kept, dropped = fetch.select_assets(active, inactive, {"MUU", "OLDE"})
    assert [a["symbol"] for a in kept] == ["AAPL", "OLDE"]  # inactive names are not classified
    assert dropped[fetch.ETP_DROP] == 1


def test_the_unfiltered_digest_is_unchanged_and_a_filtered_one_differs():
    import hashlib
    import json

    entries = {"X": {"fingerprint": "1"}, "Y": {"fingerprint": "2"}}
    # The v5/v6 definition, written out: sha256 of the sorted symbol -> fingerprint JSON.
    v6 = hashlib.sha256(json.dumps({"X": "1", "Y": "2"}, sort_keys=True).encode("utf-8")).hexdigest()
    assert fetch.set_digest(entries) == v6
    filtered = fetch.set_digest(entries, [{"sha256": "a"}, {"sha256": "b"}])
    assert filtered != v6
    assert filtered == fetch.set_digest(entries, [{"sha256": "b"}, {"sha256": "a"}])
    assert filtered != fetch.set_digest(entries, [{"sha256": "a"}, {"sha256": "c"}])


def test_merge_appends_new_days_and_refuses_a_re_adjusted_history():
    old = _bars(5, 10.0, 1.0)  # synthetic
    new = _bars(8, 10.0, 1.0)[3:]  # overlaps days 3-4, adds 5-7
    assert [b.timestamp for b in fetch.merge_bars(old, new)] == [b.timestamp for b in _bars(8, 10.0, 1.0)]
    readjusted = [ReplayBar(timestamp=b.timestamp, open=b.open, high=b.high, low=b.low, close=b.close * 0.98,
                            volume=b.volume) for b in new]  # synthetic: a dividend moved every close
    assert fetch.merge_bars(old, readjusted) is None


def test_update_extends_live_names_refetches_readjusted_ones_and_adds_listings(tmp_path):
    import json

    import pandas as pd

    from autopoiesis.replay import load_bars, save_bars

    # Synthetic cache: LIVE runs to the old end, DEAD stopped a month earlier, SPLIT will be re-adjusted.
    end0 = START + timedelta(days=59)
    hist = {"LIVE": _bars(60, 10.0, 1.0), "DEAD": _bars(30, 5.0, 1.0), "SPLIT": _bars(60, 20.0, 1.0)}
    for s, bars in hist.items():
        save_bars(tmp_path / f"{s}.json", s, bars)
    manifest = {"start": START.isoformat(), "end": end0.isoformat(),
                "assets": [{"symbol": s, "status": "active"} for s in hist],
                "symbols": {s: {"last": b[-1].timestamp.date().isoformat(), "fingerprint": s} for s, b in hist.items()}}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))

    def frame(rows):
        idx = pd.DatetimeIndex([r[1].timestamp for r in rows])
        return pd.DataFrame({"symbol": [r[0] for r in rows], "open": [r[1].open for r in rows],
                             "high": [r[1].high for r in rows], "low": [r[1].low for r in rows],
                             "close": [r[1].close for r in rows], "volume": [r[1].volume for r in rows]}, index=idx)

    calls = []

    class Client:
        def list_assets(self, status):
            raw = [{"symbol": s, "class": "us_equity", "exchange": "NYSE", "name": s} for s in ("LIVE", "SPLIT", "NEWCO")]
            return [type("A", (), {"_raw": r})() for r in raw]

        def get_bars(self, symbols, tf, start, end, **k):
            calls.append((tuple(symbols), start))
            rows = []
            for s in symbols:
                if start != START.isoformat():  # the incremental window
                    close = {"LIVE": 10.0, "SPLIT": 10.0}.get(s)  # SPLIT's history halved
                    rows += [(s, b) for b in _bars(70, close, 1.0)[52:]] if close else []
                else:  # a full refetch
                    rows += [(s, b) for b in _bars(70, 10.0 if s == "SPLIT" else 7.0, 1.0)]
            return type("R", (), {"df": frame(rows)})()

    out = fetch.update_cache(Client(), tmp_path, (START + timedelta(days=69)).isoformat())
    assert len(load_bars(tmp_path / "LIVE.json")) == 70  # extended
    assert len(load_bars(tmp_path / "DEAD.json")) == 30  # not asked about
    assert load_bars(tmp_path / "SPLIT.json")[0].close == 10.0  # refetched in full
    assert len(load_bars(tmp_path / "NEWCO.json")) == 70  # a new listing, in full
    assert ("DEAD",) not in [c[0] for c in calls] and all("DEAD" not in c[0] for c in calls)
    rec = out["updates"][-1]
    assert (rec["extended"], rec["readjusted"], rec["new_listings"]) == (1, 1, 1)
    assert out["end"] == (START + timedelta(days=69)).isoformat() and "NEWCO" in out["symbols"]
    assert out["set_sha256"] == fetch.set_digest(out["symbols"])


def test_update_refuses_a_cache_fetched_without_etps_and_leaves_it_untouched(tmp_path):
    import json

    import pytest

    # Synthetic manifest as `--exclude-etp` writes it; the client must never be reached.
    text = json.dumps({"start": "2024-01-01", "end": "2024-02-29", "assets": [], "symbols": {},
                       "etp_filter": {"sources": [{"sha256": "a"}]}, "set_sha256": "x"})
    (tmp_path / "manifest.json").write_text(text)
    with pytest.raises(ValueError, match="--exclude-etp"):
        fetch.update_cache(object(), tmp_path, "2024-03-08")
    assert (tmp_path / "manifest.json").read_text() == text


def test_another_tape_needs_its_own_cache_and_cannot_be_updated_from_the_default_one(tmp_path):
    import json

    import pytest

    with pytest.raises(SystemExit):
        fetch.main(["--end", "2021-07-30", "--feed", "sip"])
    (tmp_path / "manifest.json").write_text(json.dumps(
        {"end": "2021-07-30", "provenance": "alpaca historical bars (feed sip, adjustment all, 1Day); not synthetic",
         "symbols": {}, "assets": []}))
    with pytest.raises(ValueError, match="another feed"):
        fetch.update_cache(None, tmp_path, "2021-08-30")


def test_the_feed_and_adjustment_reach_the_broker_and_default_to_the_registered_tape():
    seen = []

    class Client:
        def get_bars(self, *a, **k):
            seen.append((k["feed"], k["adjustment"]))
            return type("Page", (), {"df": None})()

    fetch.get_bars_with_backoff(Client(), ["A"], "s", "e")
    fetch.get_bars_with_backoff(Client(), ["A"], "s", "e", feed="sip", adjustment="raw")
    assert seen == [("iex", "all"), ("sip", "raw")]


# --- the tape asked as of a past month ------------------------------------------------------------

import fetch_universe_history as history


def _rows(seed, sessions, start=0):
    return [{"t": (date(2016, 1, 4) + timedelta(days=start + i)).isoformat() + "T05:00:00Z", "v": (seed * 7919 + i * 13) % 99991 + 1.0}
            for i in range(sessions)]


class Tape:
    """SYNTHETIC. What the broker answers for a ticker as of a month, whole or for the days asked."""

    def __init__(self, bars):
        self.bars, self.whole = bars, []

    def data_get(self, path, query, api_version):
        month, out = query["asof"][:7], {}
        for t in query["symbols"].split(","):
            rows = [b for b in self.bars.get((t, month), []) if query["start"] <= b["t"][:10] <= query["end"]]
            if rows:
                out[t] = rows
        if query["start"] == "2016-01-04" and query["end"] == "2018-12-31":
            self.whole += [(t, month) for t in out]
        return {"bars": out}


def test_a_company_is_kept_once_with_its_own_days_and_the_ticker_of_each_month_is_known(monkeypatch):
    monkeypatch.setattr(history, "PACE", 0)
    day = lambda d: (date.fromisoformat(d) - date(2016, 1, 4)).days  # noqa: E731
    renamed, first, second, third = _rows(1, 1000), _rows(2, day("2016-09-01")), _rows(3, 700, start=day("2016-12-01")), _rows(4, 1000)
    bank, buyer = _rows(5, day("2016-10-01")), _rows(6, 800, start=day("2016-10-01"))
    tape = Tape({("HCP", "2016-01"): renamed, ("DOC", "2017-01"): renamed,
                 ("MON", "2016-01"): first + second, ("MON", "2017-01"): first + second,  # another took the ticker after a hole
                 ("GRUB", "2016-01"): bank + buyer, ("GRUB", "2017-01"): buyer,           # and another the next day
                 ("FB", "2016-01"): third, ("META", "2017-01"): third, ("FB", "2017-01"): _rows(7, 1000)})
    keep, raw, held, cut = history.collect(tape, {"2016-01": ["GRUB", "HCP", "MON"], "2017-01": ["DOC", "GRUB", "META", "MON"]},
                                           {"2016-01": ["FB"], "2017-01": ["FB"]}, "2016-01-04", "2018-12-31")
    assert raw == {"DOC": renamed, "MON": second, "MON@2016-01": first, "GRUB": buyer, "GRUB@2016-01": bank, "META": third}
    assert keep["MON@2016-01"] == ("MON", "2016-01") and set(cut) == {"MON", "MON@2016-01", "GRUB@2016-01"}
    assert held == {"2016-01": {"HCP": "DOC", "MON": "MON@2016-01", "GRUB": "GRUB@2016-01", "FB": "META"},
                    "2017-01": {"DOC": "DOC", "MON": "MON", "GRUB": "GRUB", "META": "META"}}
    assert ("HCP", "2016-01") not in tape.whole  # known by the month's own days, so its history is not asked for again


def test_every_query_is_as_of_its_month_and_padding_is_dropped(monkeypatch):
    monkeypatch.setattr(history, "PACE", 0)
    asked = []

    class Client:
        def data_get(self, path, query, api_version):
            asked.append((query["asof"], query.get("page_token")))
            row = {"t": "2016-01-04T05:00:00Z", "o": 1, "h": 1, "l": 1, "c": 2.0, "v": 10}
            return {"bars": {"A": [row, {**row, "v": 0}]}, "next_page_token": None if query.get("page_token") else "next"}

    got = history.traded(history.daily(Client(), ["A"], "2016-01", "2016-01-04", "2021-07-30", "raw"))
    assert asked == [("2016-01-28", None), ("2016-01-28", "next")] and [b["v"] for b in got["A"]] == [10, 10]


def _priced(*days):
    return [{"t": f"2020-01-0{i + 1}T05:00:00Z", "o": c, "h": c, "l": c, "c": c, "v": v} for i, (c, v) in enumerate(days)]


def test_an_adjustment_that_cannot_be_right_is_taken_out_and_listed():
    """SYNTHETIC bars. A spin-off counted twice, a wrong stock dividend, a plain split, and a reverse split of a falling company."""
    raw = _priced((100, 10), (60, 10), (61, 10))
    bars, out = history.adjusted(_priced((200, 0), (60, 0), (61, 0)), raw)
    assert [round(b["c"], 6) for b in bars] == [60, 60, 61] and out == [["2020-01-02", -0.7, -0.4]]
    assert [round(b["c"] * b["v"]) for b in bars] == [1000, 600, 610]  # the dollars traded, whatever the scale
    bars, out = history.adjusted(_priced((60, 0), (96, 0)), _priced((100, 10), (95, 10)))
    assert round(bars[1]["c"] / bars[0]["c"], 6) == 0.95 and len(out) == 1
    for whole, plain in (((50, 51), (100, 51)), ((1000, 700), (100, 700))):  # two for one; one for ten, and -30% on the day
        bars, out = history.adjusted(_priced(*((c, 0) for c in whole)), _priced(*((c, 10) for c in plain)))
        assert [b["c"] for b in bars] == list(whole) and out == []


def test_a_share_given_out_makes_no_move_and_other_shares_start_a_new_company(monkeypatch):
    bars, out = history.adjusted(_priced((100, 0), (50, 0), (55, 0)), _priced((100, 10), (50, 10), (55, 10)), {"2020-01-02"})
    assert [round(b["c"], 6) for b in bars] == [50, 50, 55] and out == [["2020-01-02", -0.5, -0.5]]
    rows = _priced((1, 10), (34, 20), (35, 30))
    assert len(history.own(rows, "2020-01", {}, "WLL")) == 3
    monkeypatch.setattr(history, "OTHER_SHARES", {("WLL", "2020-01-02")})
    assert history.own(rows, "2020-01", {}, "WLL") == rows[:1] and len(history.own(rows, "2020-01", {}, "KO")) == 3


def test_a_day_the_raw_bars_lack_is_no_session_and_one_the_adjusted_volume_rounds_away_is():
    bars, _ = history.adjusted(_priced((100, 0), (100, 7), (100, 0)), [_priced((1, 500), (1, 1), (1, 900))[i] for i in (0, 2)])
    assert [(b["t"][:10], b["v"]) for b in bars] == [("2020-01-01", 5.0), ("2020-01-03", 9.0)]


def test_funds_are_recognised_by_directory_name_or_list_and_a_reused_ticker_is_not():
    names = {"SHLD": ["Global X Defense Tech ETF"], "AAA": ["A Corp", "AAA ETF"], "OLD": ["iPath Old ETN"]}
    assert history.is_fund("SPY", {"SPY"}, {}) and history.is_fund("XIV", set(), {}) and history.is_fund("OLD", set(), names)
    assert not history.is_fund("EMC", {"EMC"}, {"EMC": ["Global X Emerging Markets ETF"]})  # EMC Corp then
    assert not history.is_fund("AAA", set(), names) and not history.is_fund("TWX", set(), names)
    assert history.months("2016-01-04", "2017-07-30") == ["2016-01", "2016-07", "2017-01", "2017-07"]


def test_a_lost_answer_is_asked_for_again_and_another_error_is_not(monkeypatch):
    import requests

    import fetch_universe_history as h

    monkeypatch.setattr(h.time, "sleep", lambda s: None)

    class Client:
        def __init__(self, *answers):
            self.answers = list(answers)

        def data_get(self, *a, **k):
            x = self.answers.pop(0)
            if isinstance(x, Exception):
                raise x
            return x

    assert list(h.pages(Client(requests.ReadTimeout("late"), requests.ConnectionError("gone"), {"bars": {"A": [1]}}), {})) == [{"A": [1]}]
    try:
        list(h.pages(Client(ValueError("bad request")), {}))
    except ValueError:
        return
    raise AssertionError("an error that will not pass was asked for again")
