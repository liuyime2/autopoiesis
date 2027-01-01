"""The text of a filing against the year before, and insiders' own trades: read as filed, never early.

All fixtures are synthetic. Usage: pytest tests/autopoiesis/test_research_filing_texts.py -q
"""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

from test_research_breadth import _panel

from autopoiesis.research import breadth, filings

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))


def test_only_the_words_a_reader_sees_are_counted():
    page = """<TYPE>10-K
    <ix:header><div>hiddenfact</div></ix:header><script>var code</script><style>.css{}</style>
    <p>R<span>isk</span> factors&#160;and <ix:nonNumeric>RISK</ix:nonNumeric></p><div>one</div><div>two</div>
    <table><tr><td>Revenue</td><td>1,234</td><td>5,678</td></tr></table>
    <table><tr><td>A layout table that holds a paragraph about litigation in 2021</td></tr></table>"""
    got = filings.words(page.split("\n", 1)[1])
    assert got["risk"] == 2 and got["factors"] == 1 and got["one"] == got["two"] == 1 and got["litigation"] == 1
    assert not {"hiddenfact", "code", "css", "revenue", "isk", "onetwo"} & set(got)
    assert filings.document_type(page) == "10-K"


def test_similarity_is_one_for_the_same_text_and_unknown_for_a_short_one():
    a = {"risk": 300, "loss": 300}
    assert filings.similarity(a, a) == pytest.approx(1.0)
    assert filings.similarity(a, {"growth": 600}) == 0.0
    assert filings.similarity(a, {"risk": 600}) == pytest.approx(2 ** -0.5)
    assert filings.similarity(a, {"risk": 499}) is None


def _filing(adsh, month, filed, form="10-Q", ticker="ABC"):
    return {"adsh": adsh, "cik": 7, "form": form, "month": month, "filed": filed, "ticker": ticker}


def test_a_filing_is_compared_with_the_same_form_a_year_earlier_and_nothing_later():
    old, new = {"risk": 600}, {"risk": 300, "loss": 300}
    texts = {"q1": old, "q2": {"other": 600}, "k": {"annual": 600}, "q5": new, "late": {"later": 600}}
    rows = [_filing("q1", "202103", "2021-05-01"), _filing("q2", "202106", "2021-08-01"),
            _filing("k", "202203", "2022-04-01", form="10-K"), _filing("q5", "202204", "2022-05-01"),
            _filing("late", "202103", "2022-06-01")]
    got = filings.text_measures(rows, texts.__getitem__)
    assert got == {"ABC": [("2022-05-01", {"text_same": pytest.approx(2 ** -0.5)})]}
    assert filings.text_measures(rows[:4], texts.__getitem__) == got


def _insider_zip(path):
    def tsv(*rows):
        return "".join("\t".join(r) + "\n" for r in rows)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("SUBMISSION.tsv", tsv(
            ("ACCESSION_NUMBER", "FILING_DATE", "DOCUMENT_TYPE", "ISSUERTRADINGSYMBOL", "ISSUERCIK"),
            ("n1", "03-MAY-2022", "4", "abc", "7"), ("n2", "04-MAY-2022", "4", "BRK/B", "8"),
            ("n3", "05-MAY-2022", "4/A", "ABC", "7"), ("n4", "06-MAY-2022", "4", "ABC, ABC.B", "7")))
        z.writestr("REPORTINGOWNER.tsv", tsv(
            ("ACCESSION_NUMBER", "RPTOWNERCIK", "RPTOWNER_RELATIONSHIP"),
            ("n1", "11", "Officer"), ("n2", "12", "Director,TenPercentOwner"), ("n3", "13", "Director"), ("n4", "14", "TenPercentOwner")))
        z.writestr("NONDERIV_TRANS.tsv", tsv(
            ("ACCESSION_NUMBER", "TRANS_CODE"),
            ("n1", "P"), ("n1", "P"), ("n1", "A"), ("n2", "S"), ("n3", "P"), ("n4", "P")))
    return path


def test_only_open_market_trades_of_directors_and_officers_are_read(tmp_path):
    assert filings.read_insiders(_insider_zip(tmp_path / "i.zip")) == [
        ("ABC", "2022-05-03", 11, 1), ("BRK.B", "2022-05-04", 12, -1)]


def test_a_filing_gets_every_ticker_its_company_had_then(tmp_path):
    _insider_zip(tmp_path / "i.zip")
    known = filings.issuers(tmp_path)
    assert known == {7: [("2022-05-03", ["ABC"]), ("2022-05-06", ["ABC", "ABC.B"])], 8: [("2022-05-04", ["BRK.B"])]}
    row = lambda cik, ticker, filed: {"cik": cik, "ticker": ticker, "filed": filed}  # noqa: E731
    got = filings.named([row(7, "OLD", "2022-05-01"), row(7, "", "2022-06-01"), row(9, "", "2022-06-01"), row(8, "BRKA", "2022-05-04")], known)
    assert [(r["cik"], r["ticker"]) for r in got] == [(7, "OLD"), (7, "ABC"), (7, "ABC"), (7, "ABC.B"), (9, ""), (8, "BRKA"), (8, "BRK.B")]
    # A property fund of Wells Fargo names its file `wfc-`, and one of its insiders' forms says WFC by a slip: the ticker is the bank's all the same.
    known = {1: [(f"2022-{m:02d}-03", ["WFC"]) for m in range(1, 9)], 2: [("2022-05-01", ["WFC"])]}
    got = filings.named([row(1, "WFC", "2022-05-01"), row(2, "WFC", "2022-05-02"), row(3, "WFC", "2022-05-02"), row(3, "WFC", "2025-05-02")], known)
    assert [(r["cik"], r["ticker"]) for r in got] == [(1, "WFC"), (2, ""), (3, ""), (3, "WFC")]


@pytest.mark.parametrize(("cell", "expected"), [
    ("abc", ["ABC"]), ("LEN, LEN.B", ["LEN", "LEN.B"]), ("NYSE: BRK/B", ["BRK.B"]), ("[PUMP]", ["PUMP"]), ("MSF A", ["MSF A"]), ("", [])])
def test_a_report_may_name_more_than_one_ticker(cell, expected):
    assert filings.tickers(cell) == expected


def test_insiders_are_counted_from_the_session_after_the_report_for_the_window():
    p, at = _panel(), 450
    day = lambda i: p.calendar[i].isoformat()  # noqa: E731
    breadth.attach_insiders(p, {p.symbols[3]: [[day(at), 11, 1], [day(at + 1), 12, -1], [day(at + 1), 13, -1], [day(at + 1), 13, -1]],
                                p.symbols[4]: [[day(at), 21, 1], [day(at), 21, -1]]})
    value = lambda u: breadth.FIELDS["insider_net"][0](p, u, 21, np.array([3, 4, 5]))  # noqa: E731
    assert np.isnan(value(at)).all()
    assert value(at + 1)[:2].tolist() == [1.0, 0.0] and np.isnan(value(at + 1)[2])
    assert value(at + 2)[0] == pytest.approx((1 - 2) / 3)
    assert value(at + 22)[0] == -1.0
    assert np.isnan(value(at + 23)).all()


def test_equal_values_share_a_score_and_the_order_of_columns_does_not_matter():
    x = np.array([-1.0, 0.5, -1.0, np.nan, 1.0, -1.0])
    z = breadth.level_ties(x, breadth.normal_scores(x))
    assert z[0] == z[2] == z[5] < z[1] < z[4] and z[3] == 0.0
    assert z.sum() == pytest.approx(0.0, abs=1e-12)
    order = np.array([5, 4, 3, 2, 1, 0])
    assert breadth.level_ties(x[order], breadth.normal_scores(x[order])) == pytest.approx(z[order])
    different = np.array([0.3, 0.1, 0.2])
    assert (breadth.level_ties(different, breadth.normal_scores(different)) == breadth.normal_scores(different)).all()


@pytest.mark.parametrize("name", ["fetch_filing_texts", "fetch_insiders", "fetch_managers"])
def test_nothing_is_requested_without_a_contact_address(name, tmp_path, monkeypatch):
    import requests

    tool = __import__(name)
    monkeypatch.delenv("AUTOPOIESIS_SEC_CONTACT", raising=False)
    monkeypatch.setattr(requests, "get", lambda *a, **k: pytest.fail("a request was made"))
    quarters = ["--from", "2021q3", "--to", "2021q4"] if name == "fetch_insiders" else []
    with pytest.raises(SystemExit, match="nothing was requested"):
        tool.main([*quarters, "--replay", str(tmp_path)])
    assert list(tmp_path.iterdir()) == []


def test_nothing_after_the_first_document_is_read(monkeypatch):
    """Exhibits and data files follow the form in the same submission, often in the same chunk."""
    import contextlib
    import types

    import fetch_filing_texts as tool

    def reply(*chunks):
        got = types.SimpleNamespace(status_code=200, raise_for_status=lambda: None, iter_content=lambda size: iter(chunks))
        return lambda *a, **k: contextlib.nullcontext(got)

    monkeypatch.setattr(tool.requests, "get", reply(b"<TYPE>10-Q\nrisk</DOCU", b"MENT><TYPE>EX-31 exhibit</DOCUMENT>"))
    assert tool.first_document("u", "c") == b"<TYPE>10-Q\nrisk"
    monkeypatch.setattr(tool.requests, "get", reply(b"<TYPE>10-Q\nrisk"))
    with pytest.raises(SystemExit, match="no end"):
        tool.first_document("u", "c")


def test_the_text_itself_is_never_stored(tmp_path, monkeypatch):
    import gzip

    import fetch_filing_texts as tool

    monkeypatch.setattr(tool, "SECONDS_BETWEEN", 0.0)
    monkeypatch.setattr(tool, "first_document", lambda url, contact: b"<TYPE>10-K\n<p>our secret sauce is risk</p></DOCUMENT>")
    job = (7, "n1", "10-K", str(tmp_path), "someone@example.org")
    assert tool.read(job) == "read" and tool.read(job) == "kept"
    raw = gzip.decompress((tmp_path / "n1.json.gz").read_bytes()).decode()
    assert json.loads(raw)["risk"] == 1 and "secret sauce" not in raw and "example" not in raw
    monkeypatch.setattr(tool, "first_document", lambda url, contact: b"<TYPE>8-K\n<p>words</p></DOCUMENT>")
    assert tool.read((7, "n2", "10-K", str(tmp_path), "c")) == "empty"
