"""Company accounts as they were filed, from the SEC's quarterly Financial Statement Data Sets. Research only.

Each quarterly file holds the numbers of every 10-K and 10-Q filed in that quarter, as first filed, so
a later restatement cannot leak backwards. Only `sub.txt` and `num.txt` are read, and only the figures
of the whole company in US dollars. Amended filings are left out.

A company is matched to a ticker by the name of its own data file (`aapl-20211225_htm.xml`), which is
what it traded under then. A table of today's tickers would drop the companies that have since gone.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections.abc import Iterable, Mapping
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


def read_quarter(path: Path) -> list[dict[str, Any]]:
    """One record a filing: who, when it was filed, for which month, and its figures by (tag, month, quarters)."""
    with zipfile.ZipFile(path) as archive:
        filings: dict[str, dict[str, Any]] = {
            r["adsh"]: {
                "cik": int(r["cik"]), "filed": f"{r['filed'][:4]}-{r['filed'][4:6]}-{r['filed'][6:8]}",
                "month": r["period"][:6], "figures": {},
                "ticker": (m.group(1).upper() if (m := re.match(r"([a-z.]{1,6})-\d{8}", r.get("instance", "").lower())) else ""),
            }
            for r in _rows(archive, "sub.txt") if r["form"] in FORMS and r["period"] and r["filed"]
        }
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
