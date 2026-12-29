"""What companies and their insiders filed with the SEC, as it was filed. Research only.

Company accounts come from the quarterly Financial Statement Data Sets. The text of the same filings and the
Form 4 reports of directors and officers are read by the functions at the end.

Each quarterly file holds the numbers of every 10-K and 10-Q filed in that quarter, as first filed, so
a later restatement cannot leak backwards. Only `sub.txt` and `num.txt` are read, and only the figures
of the whole company in US dollars. Amended filings are left out.

A company is matched to a ticker by the name of its own data file (`aapl-20211225_htm.xml`), which is
what it traded under then. A table of today's tickers would drop the companies that have since gone.
"""

from __future__ import annotations

import csv
import html
import io
import math
import re
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

FORMS = frozenset({"10-K", "10-Q"})
#: What is read, first tag that is present wins.
TAGS = {
    "assets": ("Assets",),
    "cash_flow": ("NetCashProvidedByUsedInOperatingActivities",
                  "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"),
    "income": ("NetIncomeLoss", "ProfitLoss"),
}
MEASURES = ("cash_profit", "accruals", "profit_change")
_WANTED = frozenset(tag for tags in TAGS.values() for tag in tags)


def month_back(yyyymm: str, months: int) -> str:
    at = int(yyyymm[:4]) * 12 + int(yyyymm[4:6]) - 1 - months
    return f"{at // 12:04d}{at % 12 + 1:02d}"


def _rows(archive: zipfile.ZipFile, name: str) -> Iterable[dict[str, str]]:
    with archive.open(name) as raw:
        yield from csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8", errors="replace"),
                                  delimiter="\t", quoting=csv.QUOTE_NONE)


def _index(archive: zipfile.ZipFile) -> list[dict[str, Any]]:
    return [
        {
            "adsh": r["adsh"], "form": r["form"],
            "cik": int(r["cik"]), "filed": f"{r['filed'][:4]}-{r['filed'][4:6]}-{r['filed'][6:8]}",
            "month": r["period"][:6],
            "ticker": (m.group(1).upper() if (m := re.match(r"([a-z.]{1,6})-\d{8}", r.get("instance", "").lower())) else ""),
        }
        for r in _rows(archive, "sub.txt") if r["form"] in FORMS and r["period"] and r["filed"]
    ]


def read_index(path: Path) -> list[dict[str, Any]]:
    """The 10-K and 10-Q filings of a quarter: number, form, who, when, for which month. No figures."""
    with zipfile.ZipFile(path) as archive:
        return _index(archive)


def read_quarter(path: Path) -> list[dict[str, Any]]:
    """One record a filing: who, when it was filed, for which month, and its figures by (tag, month, quarters)."""
    with zipfile.ZipFile(path) as archive:
        filings: dict[str, dict[str, Any]] = {r["adsh"]: {**r, "figures": {}} for r in _index(archive)}
        for r in _rows(archive, "num.txt"):
            if (r["tag"] in _WANTED and r["adsh"] in filings and r["uom"] == "USD" and r["value"]
                    and not r.get("coreg") and not r.get("segments")):
                filings[r["adsh"]]["figures"][r["tag"], r["ddate"][:6], int(r["qtrs"])] = float(r["value"])
    return list(filings.values())


def _pick(figures: Mapping[tuple[str, str, int], float], item: str, month: str, quarters: int) -> float | None:
    return next((figures[tag, month, quarters] for tag in TAGS[item] if (tag, month, quarters) in figures), None)


def measures(filings: Iterable[Mapping[str, Any]]) -> dict[str, list[tuple[str, dict[str, float]]]]:
    """Ticker -> (day filed, measures), oldest first, each using only what was filed by that day.

    A year of cash flow or income at a 10-Q is the last full year, plus this year to date, less the same
    months of last year, which the 10-Q states itself. All three measures are divided by total assets.
    """
    year: dict[tuple[int, str, str], float] = {}  # (company, item, month) -> the twelve months ending there
    out: dict[str, list[tuple[str, dict[str, float]]]] = {}
    for f in sorted(filings, key=lambda f: (f["filed"], f["month"], f["cik"])):
        cik, month, figures = f["cik"], f["month"], f["figures"]
        for item in ("cash_flow", "income"):
            for quarters in (4, 3, 2, 1):
                now = _pick(figures, item, month, quarters)
                if now is None:
                    continue
                if quarters < 4:
                    before = _pick(figures, item, month_back(month, 12), quarters)
                    full = year.get((cik, item, month_back(month, 3 * quarters)))
                    if before is None or full is None:
                        break  # a shorter period would mix a different year end; leave it unknown
                    now += full - before
                year[cik, item, month] = now
                break
        assets = _pick(figures, "assets", month, 0)
        if not f["ticker"] or assets is None or assets <= 0:
            continue
        cash, income = year.get((cik, "cash_flow", month)), year.get((cik, "income", month))
        earlier = year.get((cik, "income", month_back(month, 12)))
        row = {}
        if cash is not None:
            row["cash_profit"] = cash / assets
        if cash is not None and income is not None:
            row["accruals"] = (income - cash) / assets
        if income is not None and earlier is not None:
            row["profit_change"] = (income - earlier) / assets
        if row:
            out.setdefault(f["ticker"], []).append((f["filed"], row))
    return out


# --- the text of a filing, as word counts ---------------------------------------------------------

_HIDDEN = re.compile(r"(?is)<(ix:header|script|style)\b.*?</\1\s*>")
_TABLE = re.compile(r"(?is)<table\b.*?</table\s*>")
#: Tags that can fall inside a word. Any other tag ends one.
_INLINE = re.compile(r"(?i)</?(?:ix:[a-z]+|span|font|a|b|i|u|em|strong|sup|sub)\b[^>]*>")
_TAG = re.compile(r"<[^>]*>")
_WORD = re.compile(r"[a-z]{2,}")
MIN_WORDS = 500


def document_type(submission: str) -> str:
    """The form named by the first document of a submission."""
    m = re.search(r"<TYPE>([^\s<]+)", submission[:20_000])
    return m.group(1) if m else ""


def _plain(markup: str) -> str:
    return html.unescape(_TAG.sub(" ", _INLINE.sub("", markup)))


def _table(m: re.Match[str]) -> str:
    """The table itself, or nothing when over 15% of its letters and digits are digits."""
    text = _plain(m.group())
    digits = sum(c.isdigit() for c in text)
    return " " if digits > 0.15 * max(1, sum(c.isalnum() for c in text)) else m.group()


def words(submission: str) -> Counter[str]:
    """How often each word is used, without hidden data, tables of numbers, or numbers."""
    return Counter(_WORD.findall(_plain(_TABLE.sub(_table, _HIDDEN.sub(" ", submission))).lower()))


def similarity(a: Mapping[str, int], b: Mapping[str, int]) -> float | None:
    """Cosine of two word counts: 1 for the same mix of words. None when either has too few to judge."""
    if min(sum(a.values()), sum(b.values())) < MIN_WORDS:
        return None
    dot = sum(n * b.get(w, 0) for w, n in a.items())
    return dot / math.sqrt(sum(n * n for n in a.values()) * sum(n * n for n in b.values()))


def with_year_before(filings: Iterable[Mapping[str, Any]]) -> Iterable[tuple[Mapping[str, Any], str]]:
    """Each filing of a named company with the number of the same form a year earlier, by day filed."""
    seen: dict[tuple[int, str, str], str] = {}  # (company, form, month) -> its first filing
    for f in sorted(filings, key=lambda f: (f["filed"], f["month"], f["adsh"])):
        before = next((seen[k] for back in (12, 11, 13) if (k := (f["cik"], f["form"], month_back(f["month"], back))) in seen), None)
        seen.setdefault((f["cik"], f["form"], f["month"]), f["adsh"])
        if before is not None and f["ticker"]:
            yield f, before


def text_measures(
    filings: Iterable[Mapping[str, Any]], counts: Callable[[str], Mapping[str, int]],
) -> dict[str, list[tuple[str, dict[str, float]]]]:
    """Ticker -> (day filed, {"text_same": how alike it is to the same form a year earlier}), oldest first."""
    out: dict[str, list[tuple[str, dict[str, float]]]] = {}
    for f, before in with_year_before(filings):
        same = similarity(counts(f["adsh"]), counts(before))
        if same is not None:
            out.setdefault(f["ticker"], []).append((f["filed"], {"text_same": same}))
    return out


# --- directors and officers dealing in their own company's shares ---------------------------------

SIDES = {"P": 1, "S": -1}


def tickers(cell: str) -> list[str]:
    """The tickers a report gives: "NYSE: LEN, LEN/B" is LEN and LEN.B. Spaces do not split, "MSF A" is not Agilent."""
    parts = (part.split(":")[-1].strip(" []()*?\"'").upper() for part in re.split("[,;]", cell))
    return [part.replace("/", ".").replace("-", ".") for part in parts if part]


def read_insiders(path: Path) -> list[tuple[str, str, int, int]]:
    """(ticker, day filed, person, 1 bought or -1 sold) from a quarter of original Form 4 reports, once each."""
    with zipfile.ZipFile(path) as archive:
        reports = {
            r["ACCESSION_NUMBER"]: (tickers(r["ISSUERTRADINGSYMBOL"]),
                                    datetime.strptime(r["FILING_DATE"], "%d-%b-%Y").date().isoformat())
            for r in _rows(archive, "SUBMISSION.tsv") if r["DOCUMENT_TYPE"] == "4" and r["ISSUERTRADINGSYMBOL"]
        }
        people: dict[str, set[int]] = {}
        for r in _rows(archive, "REPORTINGOWNER.tsv"):
            if r["ACCESSION_NUMBER"] in reports and re.search(r"director|officer", r["RPTOWNER_RELATIONSHIP"] or "", re.I):
                people.setdefault(r["ACCESSION_NUMBER"], set()).add(int(r["RPTOWNERCIK"]))
        found = {
            (ticker, reports[n][1], person, SIDES[r["TRANS_CODE"]])
            for r in _rows(archive, "NONDERIV_TRANS.tsv")
            if r["TRANS_CODE"] in SIDES and (n := r["ACCESSION_NUMBER"]) in reports
            for person in people.get(n, ()) for ticker in reports[n][0]
        }
    return sorted(found)
