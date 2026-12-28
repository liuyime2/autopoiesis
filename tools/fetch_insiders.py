"""Fetch the SEC's quarterly Insider Transactions Data Sets and write who bought and who sold.

    python tools/fetch_insiders.py --from 2021q1 --to 2025q4 --replay runtime/autopoiesis/replay

Original Form 4 only; directors and officers; codes P and S. The contact address is handled as in
`fetch_filings.py`: from AUTOPOIESIS_SEC_CONTACT, to sec.gov only, never printed. Reads no price.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]

from autopoiesis.atomicio import write_json_atomic
from autopoiesis.research import filings
from fetch_filings import LAST_DAY, fetch, quarters

SOURCE = "https://www.sec.gov/files/structureddata/data/insider-transactions-data-sets/{}_form345.zip"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--from", dest="first", required=True)
    p.add_argument("--to", dest="last", required=True)
    p.add_argument("--replay", type=Path, default=ROOT / "runtime" / "autopoiesis" / "replay")
    p.add_argument("--out", default="insiders.json", help="file name inside --replay")
    args = p.parse_args(argv)
    contact = os.environ.get("AUTOPOIESIS_SEC_CONTACT", "").strip()
    if "@" not in contact or not contact.isprintable():
        raise SystemExit("AUTOPOIESIS_SEC_CONTACT is not set to an address; nothing was requested")
    folder = args.replay / "sec-insider-transactions"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    found: dict[str, list[tuple[str, int, int]]] = {}
    for quarter in quarters(args.first, args.last):
        for ticker, day, person, side in filings.read_insiders(fetch(quarter, folder, contact, SOURCE)):
            if day <= LAST_DAY:
                found.setdefault(ticker, []).append((day, person, side))
    for rows in found.values():
        rows.sort()
    write_json_atomic(args.replay / args.out, found)
    digest = hashlib.sha256((args.replay / args.out).read_bytes()).hexdigest()[:12]
    sides = [side for rows in found.values() for _, _, side in rows]
    print(json.dumps({"tickers": len(found), "bought": sides.count(1), "sold": sides.count(-1), "sha256": digest}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
