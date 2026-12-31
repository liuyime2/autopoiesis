"""Fetch the SEC's Form 13F data sets and write how the number of managers that hold each share changed.

    python tools/fetch_managers.py --replay runtime/autopoiesis/replay

The measure is that of Chen, Hong and Stein, "Breadth of ownership and stock returns" (2002), who counted mutual funds: of the managers that reported for two
quarters in a row, how many more hold the share now, as a part of all of them. Only first reports filed in time, only shares, no
options. It counts as known `KNOWN` days after the quarter's end. The SEC's lists of failed deliveries say which ticker a security
number had on a day; a company that changed its number is one company.

The contact address is handled as in `fetch_filings.py`: from AUTOPOIESIS_SEC_CONTACT, to sec.gov only, never printed. Reads no price.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import os
import re
import sys
import urllib.request
import zipfile
from bisect import bisect_left
from collections import Counter
from collections.abc import Iterable, Mapping
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]

from autopoiesis.atomicio import write_json_atomic
from fetch_filings import LAST_DAY, fetch

PAGES = "https://www.sec.gov/data-research/sec-markets-data/"
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
FIRST, LAST = 201707, 202508   # months the sets of filings end in; the next one goes on past the design years
IN_TIME = 48                   # days: 45 by law, more when that is a weekend
KNOWN = 49                     # days after the quarter's end from which it is used
FEWEST = 20                    # managers below which a change says nothing
NEAR = 200                     # days a security number keeps the ticker it was last seen with

Held = dict[str, set[str]]     # manager -> security numbers


def last_month(name: str) -> int:
    """The month the filings of a set end in: `2023q4_form13f.zip` and `01dec2024-28feb2025_form13f.zip`."""
    if m := re.match(r"(\d{4})q(\d)_", name):
        return int(m[1]) * 100 + int(m[2]) * 3
    if m := re.match(r"\d\d[a-z]{3}\d{4}-\d\d([a-z]{3})(\d{4})_", name):
        return int(m[2]) * 100 + MONTHS[m[1]]
    raise SystemExit(f"a set with an unknown name: {name!r}")


def _rows(archive: zipfile.ZipFile, name: str, *columns: str) -> Iterable[list[str]]:
    inside = next(x for x in archive.namelist() if Path(x).name.upper() == name)
    with archive.open(inside) as f:
        head = f.readline().decode("utf-8-sig").rstrip("\r\n").split("\t")
        at = [head.index(c) for c in columns]
        for line in f:
            cells = line.decode("utf-8", "replace").rstrip("\r\n").split("\t")
            if len(cells) == len(head):
                yield [cells[i].strip() for i in at]


def read_set(path: Path) -> dict[date, Held]:
    """Quarter end -> what each manager held then, from first reports that were filed in time."""
    day = lambda x: datetime.strptime(x, "%d-%b-%Y").date()  # noqa: E731
    out: dict[date, Held] = {}
    with zipfile.ZipFile(path) as archive:
        report: dict[str, set[str]] = {}
        for number, filed, kind, manager, end in _rows(archive, "SUBMISSION.TSV", "ACCESSION_NUMBER", "FILING_DATE", "SUBMISSIONTYPE", "CIK", "PERIODOFREPORT"):
            if kind == "13F-HR" and 0 < (day(filed) - day(end)).days <= IN_TIME and day(filed).isoformat() <= LAST_DAY:
                report[number] = out.setdefault(day(end), {}).setdefault(manager, set())
        for number, share, amount, kind, option in _rows(archive, "INFOTABLE.TSV", "ACCESSION_NUMBER", "CUSIP", "SSHPRNAMT", "SSHPRNAMTTYPE", "PUTCALL"):
            if number in report and kind == "SH" and not option and amount not in ("", "0"):
                report[number].add(share.upper().zfill(9))
    return {end: {m: shares for m, shares in managers.items() if shares} for end, managers in out.items()}


def read_names(paths: Iterable[Path]) -> dict[str, list[tuple[date, str]]]:
    """Security number -> the days it was on a list of failed deliveries and its ticker then, oldest first."""
    seen: dict[str, dict[date, str]] = {}
    for path in paths:
        with zipfile.ZipFile(path) as archive:
            for line in archive.read(archive.namelist()[0]).decode("latin-1").splitlines()[1:]:
                cells = [x.strip() for x in line.split("|")]
                if len(cells) > 3 and len(cells[0]) == 8 and cells[0].isdigit() and cells[2]:
                    seen.setdefault(cells[1].upper().zfill(9), {})[datetime.strptime(cells[0], "%Y%m%d").date()] = cells[2]
    return {k: sorted(v.items()) for k, v in seen.items()}


def ticker(names: Mapping[str, list[tuple[date, str]]], share: str, day: date) -> str | None:
    """The ticker the security number had nearest to `day`, looking only at lists up to `day`: later ones were not known."""
    known = names.get(share, [])
    i = bisect_left(known, (day, "")) - 1
    return known[i][1] if i >= 0 and (day - known[i][0]).days <= NEAR else None


def changes(held: Mapping[date, Held], names: Mapping[str, list[tuple[date, str]]]) -> dict[str, list[tuple[str, float, int]]]:
    """Ticker -> (day it is known, change in the part of managers that hold it, how many do), oldest first."""
    out: dict[str, list[tuple[str, float, int]]] = {}
    for before, end in itertools.pairwise(sorted(held)):
        if not 80 < (end - before).days < 100:
            continue
        both, known = held[before].keys() & held[end].keys(), end + timedelta(KNOWN)
        count = Counter(x for m in both for x in held[before][m] | held[end][m])
        name = {x: t for x, n in count.items() if n >= FEWEST and (t := ticker(names, x, known))}
        was, now = Counter[str](), Counter[str]()
        for m in both:  # by ticker, so that a new security number is not a company everybody sold and another everybody bought
            was.update({name[x] for x in held[before][m] if x in name})
            now.update({name[x] for x in held[end][m] if x in name})
        for t in was.keys() | now.keys():
            out.setdefault(t, []).append((known.isoformat(), (now[t] - was[t]) / len(both), now[t]))
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--replay", type=Path, default=ROOT / "runtime" / "autopoiesis" / "replay")
    p.add_argument("--workers", type=int, default=8)
    args = p.parse_args(argv)
    contact = os.environ.get("AUTOPOIESIS_SEC_CONTACT", "").strip()
    if "@" not in contact or not contact.isprintable():
        raise SystemExit("AUTOPOIESIS_SEC_CONTACT is not set to an address; nothing was requested")

    def listed(page: str, pattern: str) -> list[str]:
        request = urllib.request.Request(PAGES + page, headers={"User-Agent": f"research-script {contact}"})
        with urllib.request.urlopen(request, timeout=60) as reply:
            return sorted({f"https://www.sec.gov{x}" for x in re.findall(rf'href="(/[^"]*{pattern}\.zip)"', reply.read().decode())})

    def kept(name: str, urls: Iterable[str]) -> list[Path]:
        folder = args.replay / name
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        return [fetch(Path(u).stem, folder, contact, u.rsplit("/", 1)[0] + "/{}.zip") for u in urls]

    sets = kept("sec-13f", (u for u in listed("form-13f-data-sets", "form13f") if FIRST <= last_month(u.rsplit("/", 1)[1]) <= LAST))
    lists = kept("sec-failed-deliveries", (u for u in listed("fails-deliver-data", r"cnsfails\d{6}[ab][^\"]*")
                                           if FIRST <= int(re.search(r"cnsfails(\d{6})", u)[1]) <= int(LAST_DAY[:7].replace("-", ""))))
    held: dict[date, Held] = {}
    with ProcessPoolExecutor(args.workers) as pool:
        for part in pool.map(read_set, sets):
            for end, managers in part.items():
                for m, shares in managers.items():
                    held.setdefault(end, {}).setdefault(m, set()).update(shares)
    held = {end: managers for end, managers in held.items() if len(managers) > 1000}  # a few give a wrong quarter
    out = changes(held, read_names(lists))
    write_json_atomic(args.replay / "managers.json", out)
    digest = hashlib.sha256((args.replay / "managers.json").read_bytes()).hexdigest()[:12]
    print(json.dumps({"quarters": len(held), "managers": [len(held[min(held)]), len(held[max(held)])], "tickers": len(out), "sha256": digest}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
