"""News, lobbying, failed deliveries and late reports: who is meant, from when it is known, and what a missing day is. All data here are SYNTHETIC."""

import json
import types
import zipfile
from collections import Counter
from datetime import date, timedelta

import numpy as np
import pytest

import fetch_public as f
import rounds as r
from autopoiesis.research import breadth, own_alpha


def test_a_name_is_the_same_however_it_is_written():
    assert f.norm("THE J.M. SMUCKER COMPANY") == f.norm("J M SMUCKER CO") == "jm smucker"
    assert f.norm("AT&T INC.") == "at t" and f.norm("LENNAR CORP /NEW/") == "lennar" and f.norm("MACY'S, INC.") == "macys"
    assert f.norm("PROCTER & GAMBLE Co") == "procter gamble" and f.norm("O REILLY AUTOMOTIVE INC") == "oreilly automotive"
    assert f.spelled("Amazon.com, Inc.") == ("amazon com", "amazon", "com amazon") and f.spelled("SCHWAB CHARLES CORP") == ("schwab charles", "charles schwab")
    assert f.spelled("HORTON D R INC /DE/") == ("horton dr", "dr horton") and f.spelled("Lam Research Systems Corp") == ("lam research systems",)
    assert [f.asked(x) for x in ("AT&T INC.", "PROCTER & GAMBLE Co", "MACY'S, INC.", "Amazon.com, Inc.")] == ["at t", "procter gamble", "macy", "amazon"]


def _names():
    filed = [("FB", 1, "2019-02-01", "Facebook Inc"), ("META", 1, "2021-11-20", "Meta Platforms, Inc."), ("SIVB", 2, "2019-02-01", "SVB Financial Group"),
             ("APO", 3, "2019-02-01", "Apollo Inc"), ("APOL", 4, "2019-02-01", "Apollo Corp"), ("TWTR", 5, "2019-02-01", "Twitter, Inc."), ("NEW", 6, "2022-01-01", "Later Inc")]
    return f.Names(filed, {"2019-01": ["FB", "SIVB", "APO", "APOL", "TWTR", "NEW"], "2022-01": ["META", "NEW"]})


def test_a_company_is_found_by_the_name_it_had_then():
    names = _names()
    early = names.companies("2019-06-01")
    assert early == {"facebook": 1, "svb financial group": 2, "twitter": 5}   # one that failed later is there; a name of two companies is nobody's
    assert names.companies("2022-01-10") == {"meta platforms": 1, "platforms meta": 1, "later": 6}
    assert f.Names([("SCHW", 1, "2019-02-01", "Bank First"), ("FRST", 2, "2019-02-01", "First Bank")], {"2019-01": ["SCHW", "FRST"]}).companies("2019-06-01") == {"bank first": 1, "first bank": 2}
    assert names.companies("2018-12-31") == {} and "svb financial group" not in names.companies("2020-06-01")   # silent for more than a year
    assert f.companies_of(["facebook", "twitter"], early) == {1} and f.companies_of(["twitter inc"], early) == {5}   # a link under the article is no news


def _gkg(path, rows):
    head = "DATE\tNUMARTS\tCOUNTS\tTHEMES\tLOCATIONS\tPERSONS\tORGANIZATIONS\tTONE\tCAMEOEVENTIDS\tSOURCES\tSOURCEURLS"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("x.csv", "\n".join([head, *(f"20190601\t{n}\t\t\t\t\t{who}\t{tone}\t\t\thttp://x" for n, who, tone in rows)]))
    return path


def test_of_an_article_only_names_tone_and_number_are_kept(tmp_path):
    got = f.read_day(_gkg(tmp_path / "x.zip", [(3, "facebook inc;nobody", "-2.5,1,3.5,4"), (1, "nobody", "1,1,0,1"), (1, "", "1,1,0,1")]), {"facebook"})
    assert got == [(3, -2.5, ["facebook inc"])]


def test_articles_are_counted_and_a_list_of_companies_links_nobody():
    known = {c: i for i, c in enumerate("abcdefg")}
    told, both = f.count_day([(2, 1.0, ["a", "b"]), (1, -5.0, ["a"]), (1, 0.0, list("abcdef"))], known)
    assert told[0] == (4, -3.0) and told[1] == (3, 2.0) and both == {(0, 1): 2}
    near = f.peers({(0, 1): 2, (1, 2): 8})
    assert near[0] == {1: pytest.approx(2 / 20 ** 0.5)} and near[1] == {0: pytest.approx(2 / 20 ** 0.5), 2: pytest.approx(8 / 80 ** 0.5)}


def test_days_without_a_file_are_missing_and_not_zero():
    names = f.Names([("FB", 1, "2019-02-01", "Facebook Inc"), ("QQ", 2, "2019-02-01", "Quiet Inc"), ("MMM", 3, "2019-02-01", "3M Co")], {"2019-01": ["FB", "QQ", "MMM"]})
    day = lambda i: (date(2019, 3, 1) + timedelta(i)).isoformat()  # noqa: E731
    counted = [(day(i), {1: (2, 4.0)} | ({2: (1, 1.0)} if i == 0 else {}), Counter()) for i in range(120) if not 30 <= i < 40]
    told, _ = f.weeks_of_news(counted, names)
    assert {m["news_tone"] for _, m in told["FB"]} == {2.0} and told["FB"][-1][0] > day(100)   # the gap changes nothing
    assert told["QQ"][0][1] == {"news_tone": 1.0} and told["QQ"][-1][1] == told["MMM"][0][1] == {}   # not named in the season, no tone
    assert all(date.fromisoformat(d).weekday() == 5 for d, _ in told["FB"])   # the day after the last one read
    assert told["FB"][0][0] >= day(f.TONE_DAYS // 2)
    few, _ = f.weeks_of_news([c for i, c in enumerate(counted) if i % 3 == 0], names)
    assert few == {}


def _report(posted, period, dollars, by=1, own=True, client="ACME CORP", year=2020):
    return {"posted": posted, "client": client, "by_id": by, "year": year, "period": period, "kind": "Q", "income": None if own else dollars, "expenses": dollars if own else None}


def test_lobbying_counts_what_was_posted_once():
    rows = [_report("2020-04-20", "first_quarter", "100"), _report("2020-07-20", "second_quarter", "100"), _report("2020-08-30", "second_quarter", "300"),   # amended
            _report("2020-07-20", "second_quarter", "50", by=2, own=False), _report("2019-04-20", "first_quarter", "999", year=2019),
            _report("2020-10-20", "third_quarter", "40", by=2, own=False)]
    assert f.spent(rows, (2020, 2), "2020-07-25") == 200       # its own figure includes what it paid to the other
    assert f.spent(rows, (2020, 3), "2020-10-25") == 440       # the amendment in place of the report; only others reported the last quarter
    assert f.spent(rows, (2020, 1), "2020-04-19") == 0
    assert f.same_client("3M COMPANY (FORMERLY MINNESOTA MINING)", "3M CO") and f.same_client("SMITH LLC (OBO ACME CORP.)", "Acme Inc")
    assert f.same_client("AT&T SERVICES INC AND ITS AFFILIATES", "AT&T INC.") and not f.same_client("NATIONAL BEVERAGE ASSOCIATION", "National Beverage Corp")


def test_a_company_the_register_was_not_asked_about_in_full_is_missing(tmp_path):
    for i, (q, count, rows) in enumerate([("acme", 1, [_report("2020-04-20", "first_quarter", "100")]), ("quiet", 0, []), ("ca", 47372, [_report("2020-04-20", "first_quarter", "7")])]):
        (tmp_path / f"{i}.json").write_text(json.dumps({"asked": q, "count": count, "rows": rows}))
    names = f.Names([(t, i, "2020-02-01", n) for i, (t, n) in enumerate({"AC": "Acme Corp", "QQ": "Quiet Inc", "CA": "CA Inc", "NO": "Not Asked"}.items())], {"2020-01": ["AC", "QQ", "CA", "NO"]})
    got = f.read_lobbying(tmp_path, names)
    assert got.keys() == {"AC", "QQ"} and got["AC"][0] == ("2020-04-25", {"lobbying": 100.0}) and got["QQ"][0][1] == {"lobbying": 0.0}


def test_failed_deliveries_are_known_a_month_later_and_none_is_zero(tmp_path):
    path = tmp_path / "cnsfails202002a.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("x", "SETTLEMENT DATE|CUSIP|SYMBOL|QUANTITY (FAILS)|DESCRIPTION|PRICE\n20200203|1|AA|10|A|2.0\n20200204|1|AA|30|A|2.0\n20200204|2|BB|5|B|.\n")
    day, dollars = f.half_month(path)
    assert day == "2020-03-17" and dollars["AA"] == 40.0
    got = f.read_deliveries([(day, dollars)], f.Names([], {"2020-01": ["AA", "BB", "CC"]}))
    assert got == {"AA": [(day, {"failed_dollars": 40.0})], "CC": [(day, {"failed_dollars": 0.0})]}   # without a price it is missing


def test_a_report_is_compared_with_the_same_one_a_year_before():
    row = lambda filed, month, form="10-Q": {"ticker": "AA", "cik": 1, "form": form, "filed": filed, "month": month}  # noqa: E731
    got = f.read_lateness([row("2019-05-10", "201903"), row("2020-05-05", "202003"), row("2020-06-01", "202003", "10-K")])
    assert got == {"AA": [("2020-05-05", {"filed_later": -5.0})]}


def _panel(sessions=700, names=60):
    rng = np.random.default_rng(3)
    days = [d for i in range(sessions * 2) if (d := date(2021, 1, 4) + timedelta(days=i)).weekday() < 5][:sessions]
    close = 50 * np.cumprod(1 + np.outer(rng.normal(0, 0.01, sessions), rng.uniform(0.5, 1.5, names)) + rng.normal(0, 0.015, (sessions, names)), axis=0)
    return breadth.Panel(days, [f"S{i:02d}" for i in range(names)], close, close * 1.01, close * 0.99, close, rng.uniform(1e6, 2e6, close.shape), price_floor=close)


def _told(p, known, seed=1):
    rng = np.random.default_rng(seed)
    at = [p.calendar[i].isoformat() for i in known]
    rows = lambda key: {s: [(d, {key: float(rng.normal(5, 1))}) for d in at] for s in p.symbols}  # noqa: E731
    return {"news": {s: [(d, {"news_tone": float(rng.normal())}) for d in at] for s in p.symbols},
            "peers": {s: [(d, {p.symbols[(i + 1) % 60]: 0.5, p.symbols[(i + 7) % 60]: 0.25, "GONE": 1.0}) for d in at] for i, s in enumerate(p.symbols)},
            "lobbying": rows("lobbying"), "deliveries": rows("failed_dollars"), "lateness": rows("filed_later")}


@pytest.mark.parametrize("name", own_alpha.PUBLIC)
def test_nothing_is_read_before_the_day_after_it_is_known(name):
    values = []
    for later in (1, 2):   # the same until session 300, something else from then on
        p = _panel()
        breadth.attach_filings(p, {s: [(p.calendar[200].isoformat(), {"shares": 1e6})] for s in p.symbols})
        told = {source: {s: first + then for (s, first), then in zip(rows.items(), _told(p, [300], later)[source].values(), strict=True)}
                for source, rows in _told(p, [280]).items()}
        if later == 2:
            told["peers"] = {s: [rows[0], (rows[1][0], {"S30": 1.0})] for s, rows in told["peers"].items()}
        breadth.attach_public(p, told, p.calendar[-1].isoformat())
        values.append([breadth.FIELDS[name][0](p, u, 252, np.arange(60)) for u in (280, 281, 300, 301)])
    (a0, a1, a2, a3), (_, b1, b2, b3) = values
    assert np.isnan(a0).all() and np.isfinite(a1).all()
    np.testing.assert_array_equal(a1, b1)
    np.testing.assert_array_equal(a2, b2)
    assert (a3 != b3).any()
    p = _panel()
    breadth.attach_public(p, _told(p, [300]), p.calendar[299].isoformat())   # known after the last day that may be read
    assert not any(rows for source in ("news", "peers", "lobbying", "deliveries", "lateness") for rows in getattr(p, source).values())


def test_peers_are_weighed_and_the_ones_without_prices_left_out():
    p = _panel()
    breadth.attach_public(p, _told(p, [280]), p.calendar[-1].isoformat())
    idio = (p.returns[269:290] - p.market[269:290, None]).sum(axis=0)
    got = breadth.FIELDS["peers_return"][0](p, 290, 252, np.array([0, 5]))
    np.testing.assert_allclose(got, [(0.5 * idio[1] + 0.25 * idio[7]) / 0.75, (0.5 * idio[6] + 0.25 * idio[12]) / 0.75])


def _spec(p, terms):
    return {"family": "x", "level": "0.05", "judged_from": p.calendar[300].isoformat(), "setting": json.dumps({"also": list(own_alpha.PUBLIC)}), "signal": json.dumps({"terms": terms})}


def test_several_registered_signals_are_judged_as_one_with_equal_weights(tmp_path, monkeypatch, capsys):
    p = _panel(1000)
    breadth.attach_filings(p, {s: [(p.calendar[i].isoformat(), {"shares": 1e6}) for i in range(200, 1000, 63)] for s in p.symbols})
    breadth.attach_public(p, _told(p, range(200, 1000, 20)), p.calendar[-1].isoformat())
    table = r.learner.Table(p, 270, 990, [], 2, also=own_alpha.PUBLIC)
    monkeypatch.setattr(r, "PERIODS", ("dev",))
    monkeypatch.setattr(r, "load", lambda *a: (table, 270))
    monkeypatch.setattr(r, "published_signals", list)
    monkeypatch.setattr(r, "LOOK_WORLDS", 2)
    told = [{"field": x, "window": 252, "sign": s} for x, s in zip(own_alpha.PUBLIC, (1, 1, 1, -1, 1, -1), strict=True)]
    monkeypatch.setattr(r, "prereg", types.SimpleNamespace(load_spec=lambda path: _spec(p, told), load_verified_spec=lambda path, registry: (_spec(p, told), "abc", {})))
    book = tmp_path / "looks.jsonl"
    with pytest.raises(SystemExit, match="not looked at"):   # two worlds of noise do not find it
        monkeypatch.setattr(r.learner, "passes", lambda *a: False)
        r.signal(tmp_path, tmp_path / "n.spec", None, 2, book)
    assert not book.exists() and "news_tone" in capsys.readouterr().out
    _, judged, at, signs = r._ALONE[0]
    assert [table.signals[i]["terms"][0]["field"] for i in at] == list(own_alpha.PUBLIC)
    whole = r._alone((None, 0.0))
    held, net = np.zeros(60), []
    for s in (s for s in table.steps() if s.t >= judged):   # by hand: the sum of the six books, one dollar in all
        w = np.zeros(60)
        w[s.cols] = (s.weights[:, at] * signs).sum(axis=1)
        w /= np.abs(w).sum()
        day = s.returns[:, at] @ signs / np.abs((s.weights[:, at] * signs).sum(axis=1)).sum()
        day[0] -= table.how.cost * np.abs(w - held).sum()
        held = w
        net.append(day)
    assert whole["annual_pct"] == pytest.approx(r.alpha_loop.verdict(np.concatenate(net))["annual_pct"])
