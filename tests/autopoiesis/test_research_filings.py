"""Company accounts are read as filed: the right twelve months, the right ticker, nothing before its day.

All fixtures are synthetic. Usage: pytest tests/autopoiesis/test_research_filings.py -q
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

from test_research_breadth import _panel

from autopoiesis.research import breadth, filings

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

CFO, NI = "NetCashProvidedByUsedInOperatingActivities", "NetIncomeLoss"


def _quarter(path, subs, nums):
    sub = "adsh\tcik\tform\tperiod\tfiled\tinstance\n" + "".join("\t".join(r) + "\n" for r in subs)
    num = "adsh\ttag\tddate\tqtrs\tuom\tsegments\tcoreg\tvalue\n" + "".join("\t".join(r) + "\n" for r in nums)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("sub.txt", sub)
        z.writestr("num.txt", num)
    return path


def _usd(adsh, tag, month_end, quarters, value, segments="", coreg="", unit="USD"):
    return (adsh, tag, month_end, str(quarters), unit, segments, coreg, str(value))


def _company(tmp_path):
    return _quarter(tmp_path / "q.zip", [
        ("K20", "7", "10-K", "20201231", "20210220", "abc-20201231_htm.xml"),
        ("K21", "7", "10-K", "20211231", "20220218", "abc-20211231_htm.xml"),
        ("KA", "7", "10-K/A", "20211231", "20220301", "abc-20211231_htm.xml"),
        ("Q22", "7", "10-Q", "20220630", "20220805", "abc-20220630_htm.xml"),
    ], [
        _usd("K20", "Assets", "20201231", 0, 1000), _usd("K20", CFO, "20201231", 4, 90), _usd("K20", NI, "20201231", 4, 50),
        _usd("K21", "Assets", "20211231", 0, 1000), _usd("K21", CFO, "20211231", 4, 100), _usd("K21", NI, "20211231", 4, 80),
        _usd("K21", NI, "20211231", 1, 999), _usd("K21", NI, "20211231", 4, 777, segments="Region=US;"),
        _usd("K21", NI, "20211231", 4, 555, coreg="Sub"), _usd("K21", "Assets", "20211231", 0, 1, unit="EUR"),
        _usd("KA", "Assets", "20211231", 0, 5),
        _usd("Q22", "Assets", "20220630", 0, 2000), _usd("Q22", CFO, "20220630", 2, 70), _usd("Q22", CFO, "20210630", 2, 30),
        _usd("Q22", NI, "20220630", 1, 11), _usd("Q22", NI, "20220630", 2, 60), _usd("Q22", NI, "20210630", 2, 40),
    ])


def _three(row):
    return {k: v for k, v in row.items() if k in filings.MEASURES}


def test_a_year_is_rebuilt_from_the_last_annual_report_and_the_year_to_date(tmp_path):
    rows = filings.measures(filings.read_quarter(_company(tmp_path)))["ABC"]
    assert [day for day, _ in rows] == ["2021-02-20", "2022-02-18", "2022-08-05"]  # no amendment
    assert _three(rows[0][1]) == pytest.approx({"cash_profit": 0.09, "accruals": -0.04})
    assert _three(rows[1][1]) == pytest.approx({"cash_profit": 0.10, "accruals": -0.02, "profit_change": 0.03})
    # cash 100 + 70 - 30 and income 80 + 60 - 40, over 2,000 of assets
    assert _three(rows[2][1]) == pytest.approx({"cash_profit": 0.07, "accruals": -0.02})


def test_the_accounts_stand_beside_the_measures(tmp_path):
    """Whole years and balances, both a year before too; what a company does not do is 0, what it does not tell is not there."""
    path = _quarter(tmp_path / "q.zip", [("K21", "7", "10-K", "20211231", "20220218", "abc-20211231_htm.xml"), ("Q22", "7", "10-Q", "20220331", "20220505", "abc-20220331_htm.xml"),
                                        ("K22", "7", "10-K", "20221231", "20230218", "abc-20221231_htm.xml")], [
        _usd("K21", "Assets", "20211231", 0, 1000), _usd("K21", CFO, "20211231", 4, 100), _usd("K21", "StockholdersEquity", "20211231", 0, 400),
        _usd("K21", "Revenues", "20211231", 4, 900), _usd("K21", "CostOfRevenue", "20211231", 4, 500), _usd("K21", "PaymentsForRepurchaseOfCommonStock", "20211231", 4, 30),
        _usd("K21", "WeightedAverageNumberOfDilutedSharesOutstanding", "20211231", 4, 10, unit="shares"),
        _usd("Q22", "Assets", "20220331", 0, 1100), _usd("Q22", CFO, "20220331", 1, 20), _usd("Q22", CFO, "20210331", 1, 10),
        _usd("Q22", "PaymentsForRepurchaseOfCommonStock", "20210331", 1, 5),  # none this year, so nothing is said of it
        _usd("K22", "Assets", "20221231", 0, 1200), _usd("K22", CFO, "20221231", 4, 150),
        _usd("K22", "WeightedAverageNumberOfDilutedSharesOutstanding", "20221231", 4, 21, unit="shares"),  # after a split in two, both years restated
        _usd("K22", "WeightedAverageNumberOfDilutedSharesOutstanding", "20211231", 4, 20, unit="shares")])
    (_, first), (_, second), (_, third) = filings.measures(filings.read_quarter(path))["ABC"]
    assert (first["revenue"], first["gross_profit"], first["buybacks"], first["dividends"], first["inventory"], first["liabilities"], first["shares"]) == (900, 400, 30, 0, 0, 600, 10)
    assert "tax" not in first and "revenue_year_ago" not in first and "cost_of_sales" not in first
    assert (second["cash_flow"], second["buybacks"], second["assets"]) == (110, 25, 1100) and "revenue" not in second
    assert (third["cash_flow_year_ago"], third["buybacks_year_ago"], third["assets_year_ago"], third["shares"], third["shares_year_ago"]) == (100, 30, 1000, 21, 20)


def test_a_later_filing_never_changes_an_earlier_row(tmp_path):
    records = filings.read_quarter(_company(tmp_path))
    early = [r for r in records if r["filed"] < "2022-03-01"]
    assert filings.measures(records)["ABC"][:2] == filings.measures(early)["ABC"]


def test_a_quarter_without_its_annual_report_is_unknown_not_guessed(tmp_path):
    only = [r for r in filings.read_quarter(_company(tmp_path)) if r["month"] == "202206"]
    assert filings.measures(only) == {}


@pytest.mark.parametrize(("month", "back", "expected"), [("202203", 3, "202112"), ("202212", 12, "202112"), ("202201", 1, "202112")])
def test_months_are_counted_across_a_year_end(month, back, expected):
    assert filings.month_back(month, back) == expected


@pytest.mark.parametrize("name", filings.MEASURES)
def test_a_filing_is_used_from_the_session_after_its_day_and_then_expires(name):
    p = _panel()
    symbol, at = p.symbols[3], 450
    breadth.attach_filings(p, {symbol: [[p.calendar[at].isoformat(), {name: 0.5}]]})
    value = lambda u: breadth.FIELDS[name][0](p, u, 252, np.array([3, 4]))  # noqa: E731
    assert np.isnan(value(at)).all()
    assert value(at + 1)[0] == 0.5 and np.isnan(value(at + 1)[1])
    assert value(at + breadth.FILING_LIFE)[0] == 0.5
    assert np.isnan(value(at + breadth.FILING_LIFE + 1)).all()


def test_nothing_is_requested_without_a_contact_address(tmp_path, monkeypatch):
    import fetch_filings as tool

    monkeypatch.delenv("AUTOPOIESIS_SEC_CONTACT", raising=False)
    monkeypatch.setattr(tool, "fetch", lambda *a: pytest.fail("a request was made"))
    with pytest.raises(SystemExit, match="nothing was requested"):
        tool.main(["--from", "2021q3", "--to", "2021q4", "--replay", str(tmp_path)])
    assert list(tmp_path.iterdir()) == []


def test_no_filing_after_the_last_day_is_written_and_the_address_is_not_printed(tmp_path, monkeypatch, capsys):
    import fetch_filings as tool

    monkeypatch.setenv("AUTOPOIESIS_SEC_CONTACT", "someone@example.org")
    monkeypatch.setattr(tool, "LAST_DAY", "2022-03-01")
    archive = _company(tmp_path)
    monkeypatch.setattr(tool, "fetch", lambda quarter, folder, contact: archive)
    assert tool.main(["--from", "2021q4", "--to", "2021q4", "--replay", str(tmp_path)]) == 0
    assert "2022-08-05" not in (tmp_path / "filings.json").read_text()
    assert "2022-02-18" in (tmp_path / "filings.json").read_text()
    assert "someone" not in capsys.readouterr().out


def test_quarters_run_across_a_year_end():
    import fetch_filings as tool

    assert tool.quarters("2020q3", "2021q2") == ["2020q3", "2020q4", "2021q1", "2021q2"]
