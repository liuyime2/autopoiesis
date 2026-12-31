"""Fetch the SEC's quarterly Financial Statement Data Sets and write the measures the filing signals read.

    python tools/fetch_filings.py --from 2019q3 --to 2025q4 --replay runtime/autopoiesis/replay

The SEC asks automated clients to say who to contact. That address is the account holder's to give: it is
read from AUTOPOIESIS_SEC_CONTACT, sent to sec.gov and nowhere else, and never printed. Without it nothing
is requested. One request at a time, and a file already on disk is not asked for again. Reads no price.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
import urllib.request
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from autopoiesis.atomicio import write_json_atomic
from autopoiesis.research import filings

SOURCE = "https://www.sec.gov/files/dera/data/financial-statement-data-sets/{}.zip"
#: No filing after this day is written: later data must not be able to choose anything.
LAST_DAY = "2025-10-31"


def quarters(first: str, last: str) -> list[str]:
    def number(q: str) -> int:
        year, _, part = q.lower().partition("q")
        if not (year.isdigit() and part in {"1", "2", "3", "4"}):
            raise SystemExit(f"a quarter looks like 2021q3, not {q!r}")
        return int(year) * 4 + int(part) - 1
    a, b = number(first), number(last)
    if a > b:
        raise SystemExit(f"{first} is after {last}")
    return [f"{n // 4}q{n % 4 + 1}" for n in range(a, b + 1)]


def fetch(quarter: str, folder: Path, contact: str, source: str = SOURCE) -> Path:
    path = folder / f"{quarter}.zip"
    if path.exists():
        return path
    part = path.with_suffix(".part")
    request = urllib.request.Request(source.format(quarter), headers={"User-Agent": f"research-script {contact}"})
    with urllib.request.urlopen(request, timeout=300) as reply, part.open("wb") as out:
        shutil.copyfileobj(reply, out)
    if not zipfile.is_zipfile(part):
        part.unlink()
        raise SystemExit(f"{quarter}: the reply is not a zip file")
    part.chmod(0o600)
    part.replace(path)
    time.sleep(1.0)
    return path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--from", dest="first", required=True)
    p.add_argument("--to", dest="last", required=True)
    p.add_argument("--replay", type=Path, default=ROOT / "runtime" / "autopoiesis" / "replay")
    p.add_argument("--out", default="filings.json", help="file name inside --replay")
    args = p.parse_args(argv)
    contact = os.environ.get("AUTOPOIESIS_SEC_CONTACT", "").strip()
    if "@" not in contact or not contact.isprintable():
        raise SystemExit("AUTOPOIESIS_SEC_CONTACT is not set to an address; nothing was requested")
    wanted = quarters(args.first, args.last)
    folder = args.replay / "sec-financial-statements"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    paths = [fetch(q, folder, contact) for q in wanted]
    with ProcessPoolExecutor(4) as pool:
        records = [r for part in pool.map(filings.read_quarter, paths) for r in part if r["filed"] <= LAST_DAY]
    records = filings.named(records, filings.issuers(args.replay / "sec-insider-transactions"))
    found = filings.measures(records)
    write_json_atomic(args.replay / args.out, found)
    digest = hashlib.sha256((args.replay / args.out).read_bytes()).hexdigest()[:12]
    named = sum(1 for r in records if r["ticker"])
    print(json.dumps({"quarters": [wanted[0], wanted[-1]], "filings": len(records), "with_a_ticker": named,
                      "tickers": len(found), "rows": sum(map(len, found.values())), "sha256": digest}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
