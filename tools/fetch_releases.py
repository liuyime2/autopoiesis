"""Read the earnings releases companies filed with the SEC: the press release attached to an 8-K under item 2.02.

    python tools/fetch_releases.py --replay runtime/autopoiesis/replay [--tickers more.json]

For the companies whose 10-K and 10-Q texts are on disk, and any named, 2015-07 to 2025-10. The text is kept on this machine, compressed, under the
replay folder, and is never committed. The contact address is handled as in `fetch_filing_texts.py`: from AUTOPOIESIS_SEC_CONTACT, to
sec.gov only, never printed. All workers together ask at most five times a second. What is on disk is not asked for again. Reads no price.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]

from autopoiesis.atomicio import write_json_atomic
from autopoiesis.research import filings
from fetch_filing_texts import SECONDS_BETWEEN, SOURCE, WORKERS

LIST = "https://data.sec.gov/submissions/{}"
FIRST_DAY, LAST_DAY = "2015-07-01", "2025-10-31"
LARGEST = 40_000_000
_DOCUMENT = re.compile(rb"<DOCUMENT>\s*<TYPE>([^\s<]+)")
_END = b"</DOCUMENT>"


def ask(url: str, contact: str, enough: Any = None) -> bytes | None:
    """The answer, up to where `enough` finds what it needs. None if the page is not there."""
    for wait in (5, 30, 120, 600, None):
        try:
            with requests.get(url, headers={"User-Agent": f"research-script {contact}"}, stream=True, timeout=120) as reply:
                if reply.status_code == 404:
                    return None
                if reply.status_code in (403, 429):
                    raise SystemExit(f"sec.gov refused with {reply.status_code}; stopping")
                reply.raise_for_status()
                body = bytearray()
                for chunk in reply.iter_content(1 << 18):
                    body += chunk
                    if (enough and enough(body)) or len(body) > LARGEST:
                        break
                return bytes(body)
        except requests.RequestException as exc:
            if wait is None:
                raise SystemExit(f"sec.gov did not answer: {type(exc).__name__} for {url}") from None
            time.sleep(wait)
    return None


def release(submission: bytes) -> bytes | None:
    """The first exhibit 99 of a submission, or None while it is not there to its end."""
    for m in _DOCUMENT.finditer(submission):
        if m.group(1).upper().startswith(b"EX-99"):
            end = submission.find(_END, m.end())
            return submission[m.start():end] if end >= 0 else None
    return None


def results(answer: dict[str, Any]) -> list[tuple[str, str, str]]:
    """(accession number, day filed, time accepted) of the original 8-Ks with item 2.02 in one part of a company's list."""
    keys = ("accessionNumber", "filingDate", "acceptanceDateTime", "form", "items")
    return [(adsh, day, at) for adsh, day, at, form, items in zip(*(answer[k] for k in keys), strict=True)
            if form == "8-K" and "2.02" in items.split(",") and FIRST_DAY <= day <= LAST_DAY]


def listed(job: tuple[int, str, str]) -> list[tuple[int, str, str, str]]:
    cik, folder, contact = job
    path = Path(folder) / f"list-{cik}.json"
    if not path.exists():
        found: list[tuple[str, str, str]] = []
        names = [f"CIK{cik:010d}.json"]
        for name in names:
            began = time.monotonic()
            body = ask(LIST.format(name), contact)
            if body is not None:
                answer = json.loads(body)
                if "filings" in answer:
                    names += [f["name"] for f in answer["filings"]["files"] if f["filingTo"] >= FIRST_DAY and f["filingFrom"] <= LAST_DAY]
                    answer = answer["filings"]["recent"]
                found += results(answer)
            time.sleep(max(0.0, SECONDS_BETWEEN - (time.monotonic() - began)))
        write_json_atomic(path, sorted(set(found)))
    return [(cik, *row) for row in json.loads(path.read_text(encoding="utf-8"))]


def read(job: tuple[int, str, str, str]) -> str:
    cik, adsh, folder, contact = job
    path = Path(folder) / f"{adsh}.html.gz"
    if path.exists():
        return "kept"
    began = time.monotonic()
    body = ask(SOURCE.format(cik, adsh), contact, enough=release)
    text = (release(body) if body else None) or b""
    part = path.with_suffix(".part")
    part.write_bytes(gzip.compress(text, 6, mtime=0))
    part.chmod(0o600)
    part.replace(path)
    time.sleep(max(0.0, SECONDS_BETWEEN - (time.monotonic() - began)))
    return "read" if text else "no release"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--replay", type=Path, default=ROOT / "runtime" / "autopoiesis" / "replay")
    p.add_argument("--limit", type=int, default=0, help="only this many companies")
    p.add_argument("--tickers", type=Path, help="JSON list of companies to read besides those whose filings are on disk")
    args = p.parse_args(argv)
    contact = os.environ.get("AUTOPOIESIS_SEC_CONTACT", "").strip()
    if "@" not in contact or not contact.isprintable():
        raise SystemExit("AUTOPOIESIS_SEC_CONTACT is not set to an address; nothing was requested")
    have = {path.name[:-8] for path in (args.replay / "sec-filing-words").glob("*.json.gz")}
    also = set(json.loads(args.tickers.read_text(encoding="utf-8"))) if args.tickers else set()
    index = [r for path in sorted((args.replay / "sec-financial-statements").glob("*.zip")) for r in filings.read_index(path)]
    index = filings.named(index, filings.issuers(args.replay / "sec-insider-transactions"))
    ciks = sorted({r["cik"] for r in index if r["adsh"] in have or r["ticker"] in also})
    ciks = ciks[:args.limit or None]
    folder = args.replay / "sec-releases"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    done: Counter[str] = Counter()
    with ProcessPoolExecutor(WORKERS) as pool:
        rows = [r for part in pool.map(listed, [(c, str(folder), contact) for c in ciks]) for r in part]
        print(json.dumps({"companies": len(ciks), "releases": len(rows)}), flush=True)
        for i, state in enumerate(pool.map(read, [(cik, adsh, str(folder), contact) for cik, adsh, _, _ in rows], chunksize=4), 1):
            done[state] += 1
            if i % 500 == 0:
                print(f"{i} of {len(rows)}: {dict(done)}", flush=True)
    if not args.limit:
        write_json_atomic(folder / "index.json", rows)
    print(json.dumps({"releases": len(rows), **done}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
