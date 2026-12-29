"""Reading earnings releases from SEC submissions. All text here is SYNTHETIC; nothing is requested."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import fetch_releases as f

BODY = (b"<SEC-DOCUMENT>\n<DOCUMENT>\n<TYPE>8-K\n<TEXT>form</TEXT>\n</DOCUMENT>\n<DOCUMENT>\n<TYPE>EX-99.1\n<TEXT>Record quarter</TEXT>\n</DOCUMENT>\n"
        b"<DOCUMENT>\n<TYPE>EX-99.2\n<TEXT>slides</TEXT>\n</DOCUMENT>")


def test_the_first_exhibit_99_is_the_release():
    assert b"Record quarter" in f.release(BODY) and b"slides" not in f.release(BODY)
    assert f.release(BODY[:BODY.index(b"Record")]) is None  # not there to its end: read on
    assert f.release(BODY[:BODY.index(b"<DOCUMENT>\n<TYPE>EX-99.1")]) is None


def test_only_original_results_filings_in_the_window_are_listed():
    answer = {"accessionNumber": ["a", "b", "c", "d"], "filingDate": ["2020-01-30", "2020-02-01", "2014-01-30", "2020-04-30"],
              "acceptanceDateTime": ["t"] * 4, "form": ["8-K", "8-K", "8-K", "8-K/A"], "items": ["2.02,9.01", "5.02", "2.02", "2.02"]}
    assert f.results(answer) == [("a", "2020-01-30", "t")]


def test_nothing_is_requested_without_a_contact(monkeypatch, tmp_path):
    monkeypatch.delenv("AUTOPOIESIS_SEC_CONTACT", raising=False)
    monkeypatch.setattr(f.requests, "get", lambda *a, **k: pytest.fail("a request was made"))
    with pytest.raises(SystemExit, match="nothing was requested"):
        f.main(["--replay", str(tmp_path)])
