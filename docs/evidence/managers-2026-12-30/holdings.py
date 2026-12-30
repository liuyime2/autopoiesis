"""The shape of what seven managers report holding (form 13F), read from sec.gov. It describes them and chooses nothing.

    set -a; . "$ENVFILE"; set +a; python -I docs/evidence/managers-2026-12-30/holdings.py

Shares held long in the US, without options. `changed` compares two quarter ends, so trades undone in between are not in it.
"""
from __future__ import annotations

import json
import os
import time
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter

MANAGERS = {"Berkshire Hathaway": 1067983, "Renaissance Technologies": 1037389, "Two Sigma Investments": 1179392, "AQR": 1167557,
            "D. E. Shaw": 1009207, "Citadel Advisors": 1423053, "Millennium": 1273087}


def get(url: str) -> bytes:
    time.sleep(0.25)
    asked = urllib.request.Request(url, headers={"User-Agent": os.environ["AUTOPOIESIS_SEC_CONTACT"]})
    return urllib.request.urlopen(asked, timeout=60).read()


def holdings(cik: int, filing: str) -> tuple[Counter[str], Counter[str]]:
    """Dollars and shares by CUSIP."""
    base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{filing.replace('-', '')}/"
    files = [x["name"] for x in json.loads(get(base + "index.json"))["directory"]["item"]]
    root = ET.fromstring(get(base + next(f for f in files if f.lower().endswith(".xml") and "primary_doc" not in f)))
    ns = {"n": root.tag.split("}")[0][1:]}
    dollars: Counter[str] = Counter()
    shares: Counter[str] = Counter()
    for row in root.findall("n:infoTable", ns):
        if row.find("n:putCall", ns) is None and row.findtext("n:shrsOrPrnAmt/n:sshPrnamtType", "", ns) == "SH":
            cusip = row.findtext("n:cusip", "", ns).upper()
            dollars[cusip] += float(row.findtext("n:value", "0", ns))
            shares[cusip] += float(row.findtext("n:shrsOrPrnAmt/n:sshPrnamt", "0", ns))
    return dollars, shares


for name, cik in MANAGERS.items():
    recent = json.loads(get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))["filings"]["recent"]
    last = [i for i, form in enumerate(recent["form"]) if form == "13F-HR"][:2]
    (now, n), (then, m) = (holdings(cik, recent["accessionNumber"][i]) for i in last)
    price = {c: then[c] / m[c] for c in m if m[c]} | {c: now[c] / n[c] for c in n if n[c]}
    total, top = sum(now.values()), [x for _, x in now.most_common(10)]
    changed = sum(abs(n[c] - m[c]) * price.get(c, 0) for c in {*n, *m}) / (total + sum(then.values()))
    print(f"{name} | {recent['reportDate'][last[0]]} | {len(now)} names | largest {top[0] / total:.1%} | top 10 {sum(top) / total:.1%} | changed {changed:.0%}")
