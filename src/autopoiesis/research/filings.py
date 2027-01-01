"""What companies and their insiders filed with the SEC, as it was filed. Research only.

Company accounts come from the quarterly Financial Statement Data Sets. The text of the same filings and the
Form 4 reports of directors and officers are read by the functions at the end.

Each quarterly file holds the numbers of every 10-K and 10-Q filed in that quarter, as first filed, so
a later restatement cannot leak backwards. Only `sub.txt` and `num.txt` are read, and only the figures
of the whole company in US dollars. Amended filings are left out.

A company is matched to a ticker by the name of its own data file (`aapl-20211225_htm.xml`), which is
what it traded under then, and by the tickers on its insiders' reports of that time (`named`). A table of
today's tickers would drop the companies that have since gone.
"""

from __future__ import annotations

import bisect
import csv
import functools
import html
import io
import math
import re
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

FORMS = frozenset({"10-K", "10-Q"})
AROUND = 365       # days before and after within which a Form 4 says whose ticker it is
#: What is read, first tag that is present wins.
TAGS = {
    "assets": ("Assets",),
    "cash_flow": ("NetCashProvidedByUsedInOperatingActivities",
                  "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"),
    "income": ("NetIncomeLoss", "ProfitLoss"),
    # what a formula may read besides; the first tag a company used counts
    "revenue": ("Revenues", "SalesRevenueNet", "RevenueFromContractWithCustomerExcludingAssessedTax",
                "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueGoodsNet"),
    "gross_profit": ("GrossProfit",),
    "cost_of_sales": ("CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"),
    "operating_income": ("OperatingIncomeLoss",),
    "overhead": ("SellingGeneralAndAdministrativeExpense", "GeneralAndAdministrativeExpense"),
    "research": ("ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"),
    "tax": ("IncomeTaxExpenseBenefit",),
    "stock_pay": ("ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"),
    "depreciation": ("DepreciationDepletionAndAmortization", "DepreciationAndAmortization", "DepreciationAmortizationAndAccretionNet", "Depreciation"),
    "capex": ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets", "PaymentsToAcquireOtherPropertyPlantAndEquipment"),
    "buybacks": ("PaymentsForRepurchaseOfCommonStock",),
    "dividends": ("PaymentsOfDividendsCommonStock", "PaymentsOfDividends"),
    "acquisitions": ("PaymentsToAcquireBusinessesNetOfCashAcquired",),
    "cash": ("CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"),
    "receivables": ("AccountsReceivableNetCurrent", "ReceivablesNetCurrent"),
    "inventory": ("InventoryNet", "InventoryNetOfAllowancesCustomerAdvancesAndProgressBillings", "InventoryFinishedGoodsNetOfReserves",
                  "InventoryFinishedGoods", "EnergyRelatedInventory", "RetailRelatedInventoryMerchandise"),
    "property": ("PropertyPlantAndEquipmentNet", "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization"),
    "goodwill": ("Goodwill",),
    "current_assets": ("AssetsCurrent",),
    "current_liabilities": ("LiabilitiesCurrent",),
    "liabilities": ("Liabilities",),
    "equity": ("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
    "debt": ("LongTermDebtNoncurrent", "LongTermDebt", "LongTermDebtAndCapitalLeaseObligations"),
    "shares": ("WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageNumberOfSharesOutstandingBasic"),
}
MEASURES = ("cash_profit", "accruals", "profit_change")
BALANCES = ("assets", "cash", "receivables", "inventory", "property", "goodwill", "current_assets", "current_liabilities", "liabilities", "equity", "debt")
#: A company that does none of these says nothing about them, so nothing said is 0. Of the rest, nothing said is not known.
NONE_IS_ZERO = frozenset({"research", "buybacks", "dividends", "acquisitions", "inventory", "goodwill"})
YEAR_AGO = "_year_ago"
FLOWS = tuple(x for x in TAGS if x not in (*BALANCES, "shares"))
#: item -> the two it is the difference of, where a company does not state it
LEFT_FROM = {"gross_profit": ("revenue", "cost_of_sales"), "liabilities": ("assets", "equity")}
ACCOUNTS = (*(x for x in FLOWS if x != "cost_of_sales"), *BALANCES)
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
            if (r["tag"] in _WANTED and r["adsh"] in filings and r["uom"] == ("shares" if r["tag"] in TAGS["shares"] else "USD") and r["value"]
                    and not r.get("coreg") and not r.get("segments")):
                filings[r["adsh"]]["figures"][r["tag"], r["ddate"][:6], int(r["qtrs"])] = float(r["value"])
    return list(filings.values())


def _pick(figures: Mapping[tuple[str, str, int], float], item: str, month: str, quarters: int) -> float | None:
    found = next((figures[tag, month, quarters] for tag in TAGS[item] if (tag, month, quarters) in figures), None)
    if found is None and item in LEFT_FROM:
        whole, part = (_pick(figures, x, month, quarters) for x in LEFT_FROM[item])
        return None if whole is None or part is None else whole - part
    return found


def _twelve_months(figures: Mapping[tuple[str, str, int], float], item: str, month: str, known: Mapping[tuple[int, str, str], float],
                   cik: int) -> float | None:
    """The last full year, plus this year to date, less the same months of last year, which a 10-Q states itself."""
    said = [q for q in (4, 3, 2, 1) if _pick(figures, item, month, q) is not None]
    if not said and item in NONE_IS_ZERO:  # as many months as the filing covers, with nothing in them
        said = [q for q in (4, 3, 2, 1) if _pick(figures, "cash_flow", month, q) is not None]
    if not said:
        return None
    zero = 0.0 if item in NONE_IS_ZERO else None
    now, quarters = _pick(figures, item, month, said[0]), said[0]
    now = zero if now is None else now
    if quarters == 4 or now is None:
        return now
    before = _pick(figures, item, month_back(month, 12), quarters)
    before, year = zero if before is None else before, known.get((cik, item, month_back(month, 3 * quarters)))
    return None if before is None or year is None else now + (year - before)  # a shorter period would mix a different year end


def measures(filings: Iterable[Mapping[str, Any]]) -> dict[str, list[tuple[str, dict[str, float]]]]:
    """Ticker -> (day filed, measures), oldest first, each using only what was filed by that day.

    The three measures are a year of cash flow or income over total assets. Beside them stand the accounts themselves for `formula`: a year of
    each flow, each balance, and both a year before, in dollars; and the shares, both years as this filing counts them, so that a split between is no growth.
    """
    known: dict[tuple[int, str, str], float] = {}  # (company, item, month) -> the twelve months ending there, or the balance
    out: dict[str, list[tuple[str, dict[str, float]]]] = {}
    for f in sorted(filings, key=lambda f: (f["filed"], f["month"], f["cik"])):
        cik, month, figures = f["cik"], f["month"], f["figures"]
        for item in FLOWS:
            if (flow := _twelve_months(figures, item, month, known, cik)) is not None:
                known[cik, item, month] = flow
        for item in BALANCES:
            now = _pick(figures, item, month, 0)
            if now is not None or (item in NONE_IS_ZERO and _pick(figures, "assets", month, 0) is not None):
                known[cik, item, month] = now or 0.0
        assets = _pick(figures, "assets", month, 0)
        if not f["ticker"] or assets is None or assets <= 0:
            continue
        cash, income = known.get((cik, "cash_flow", month)), known.get((cik, "income", month))
        earlier = known.get((cik, "income", month_back(month, 12)))
        row = {}
        if cash is not None:
            row["cash_profit"] = cash / assets
        if cash is not None and income is not None:
            row["accruals"] = (income - cash) / assets
        if income is not None and earlier is not None:
            row["profit_change"] = (income - earlier) / assets
        if row:
            for name, at in (("", month), (YEAR_AGO, month_back(month, 12))):
                row.update({item + name: v for item in ACCOUNTS if (v := known.get((cik, item, at))) is not None})
                shares = next((v for q in (1, 4, 2, 3) if (v := _pick(figures, "shares", at, q))), None)
                if shares:
                    row["shares" + name] = shares
            out.setdefault(f["ticker"], []).append((f["filed"], row))
    return out


# --- which ticker a company traded under ----------------------------------------------------------


@functools.lru_cache(maxsize=2)
def issuers(folder: Path) -> dict[int, list[tuple[str, list[str]]]]:
    """Company -> (day filed, tickers) of every Form 4 on its shares, oldest first. About one company in ten names its accounts' file after itself
    and not its ticker (General Mills, Cloudflare), and a second class of shares is never named there (GOOGL); the form states them all."""
    out: dict[int, dict[str, list[str]]] = {}
    for path in sorted(folder.glob("*.zip")):
        with zipfile.ZipFile(path) as archive:
            for r in _rows(archive, "SUBMISSION.tsv"):
                if r["DOCUMENT_TYPE"] == "4" and r["ISSUERTRADINGSYMBOL"] and (names := tickers(r["ISSUERTRADINGSYMBOL"])):
                    out.setdefault(int(r["ISSUERCIK"]), {})[datetime.strptime(r["FILING_DATE"], "%d-%b-%Y").date().isoformat()] = names
    return {cik: sorted(days.items()) for cik, days in out.items()}


def nearest(at: Sequence[tuple[str, Any]], day: str) -> Any:
    """What the dated list says closest in time to `day`."""
    i = bisect.bisect_left(at, day, key=lambda x: x[0])
    return min(at[max(0, i - 1):i + 1], key=lambda x: abs((date.fromisoformat(x[0]) - date.fromisoformat(day)).days))[1]


def owners(known: Mapping[int, Sequence[tuple[str, list[str]]]]) -> Callable[[str, str], int | None]:
    """Who has a ticker on a day: the company with the most days of Form 4 on it in the year around, or None if nobody has one.

    Measured 2027-01-01: a file name or a slip on one form gave WFC to a property fund of Wells Fargo, AXP to AirXpanders, MPC to MPLX and EQT to a private trust."""
    claims: dict[str, list[tuple[str, int]]] = {}
    for cik, days in known.items():
        for day, names in days:
            for t in names:
                claims.setdefault(t, []).append((day, cik))
    for c in claims.values():
        c.sort()

    def owner(ticker: str, day: str) -> int | None:
        at, d = claims.get(ticker, []), date.fromisoformat(day)
        near = at[bisect.bisect_left(at, ((d - timedelta(AROUND)).isoformat(), 0)):bisect.bisect_right(at, ((d + timedelta(AROUND)).isoformat(), 1 << 62))]
        return Counter(cik for _, cik in near).most_common(1)[0][0] if near else None
    return owner


def named(rows: Iterable[Mapping[str, Any]], known: Mapping[int, Sequence[tuple[str, list[str]]]]) -> list[dict[str, Any]]:
    """Each filing once for every ticker of its company: the one in its own file name, and those on the Form 4 nearest to it in time,
    unless another company has that ticker."""
    out, owner = [], owners(known)
    for r in rows:
        names = [r["ticker"]] if r["ticker"] else []
        if at := known.get(r["cik"]):
            names += [t for t in nearest(at, r["filed"]) if t not in names]
        mine = [t for t in names if owner(t, r["filed"]) in (None, r["cik"])]
        out += [{**r, "ticker": t} for t in mine] or [{**r, "ticker": ""}]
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
