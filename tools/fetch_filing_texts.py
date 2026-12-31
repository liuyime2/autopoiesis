"""Read the text of 10-K and 10-Q filings from the SEC and write how much each reads like the year before.

    python tools/fetch_filing_texts.py --replay runtime/autopoiesis/replay

Which filings: those listed in the quarterly data sets `fetch_filings.py` left on disk, for companies that
were a member at any weekly reset. Only word counts are kept, never the text. The contact address comes from
AUTOPOIESIS_SEC_CONTACT, goes to sec.gov and nowhere else, and is never printed. All workers together ask at
most five times a second, and a filing already read is not asked for again. Reads no return.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]

from autopoiesis.atomicio import write_json_atomic
from autopoiesis.research import breadth, filings
from fetch_filings import LAST_DAY

SOURCE = "https://www.sec.gov/Archives/edgar/data/{}/{}.txt"
WORKERS = 12
SECONDS_BETWEEN = WORKERS / 5.0  # for each worker
END = b"</DOCUMENT>"
LARGEST = 80_000_000


def first_document(url: str, contact: str) -> bytes | None:
    """The submission up to the end of its first document, which is the form itself. None if it is not there."""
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
                    seen = max(0, len(body) - len(END))
                    body += chunk
                    if (end := body.find(END, seen)) >= 0:
                        return bytes(body[:end])  # the chunk goes on into the exhibits
                    if len(body) > LARGEST:
                        break
                raise SystemExit(f"{url}: the first document has no end")
        except requests.RequestException as exc:
            if wait is None:
                status = getattr(exc.response, "status_code", "no answer")
                raise SystemExit(f"sec.gov did not answer: {type(exc).__name__} ({status}) for {url}") from None
            time.sleep(wait)
    return None


def read(job: tuple[int, str, str, str, str]) -> str:
    cik, adsh, form, folder, contact = job
    path = Path(folder) / f"{adsh}.json.gz"
    if path.exists():
        return "kept"
    began = time.monotonic()
    body = first_document(SOURCE.format(cik, adsh), contact)
    counts: Counter[str] = Counter()
    if body is not None:
        text = body.decode("utf-8", errors="replace")
        if filings.document_type(text) == form:
            counts = filings.words(text)
    part = path.with_suffix(".part")
    part.write_bytes(gzip.compress(json.dumps(counts, sort_keys=True).encode(), 6, mtime=0))
    part.chmod(0o600)
    part.replace(path)
    time.sleep(max(0.0, SECONDS_BETWEEN - (time.monotonic() - began)))
    return "read" if counts else "empty"


def wanted(replay: Path, phase: str = "dev", since: str = "2019-07-01") -> list[dict]:
    """Every 10-K and 10-Q filed from `since` to the end of the phase, of a company that was a member at any weekly reset."""
    import signal_breadth

    panel, start, end = signal_breadth.load(phase, replay)
    last = min(LAST_DAY, signal_breadth.PHASES[phase][4].isoformat())
    names = {panel.symbols[c] for t in range(start, end, breadth.EVERY) for c in panel.members(t - breadth.DELAY)}
    rows = [r for path in sorted((replay / "sec-financial-statements").glob("*.zip"))
            for r in filings.read_index(path) if since <= r["filed"] <= last]
    rows = filings.named(rows, filings.issuers(replay / "sec-insider-transactions"))
    companies = {r["cik"] for r in rows if panel.holder(r["ticker"], r["filed"]) in names}
    return [r for r in rows if r["cik"] in companies]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--replay", type=Path, default=ROOT / "runtime" / "autopoiesis" / "replay")
    p.add_argument("--out", default="filing-texts.json", help="file name inside --replay")
    p.add_argument("--phase", choices=["dev", "confirm"], default="dev", help="whose members: 2021-2025 or 2017-2021")
    p.add_argument("--since", default="2019-07-01", help="first filing day; a year before the first text to be compared")
    p.add_argument("--limit", type=int, default=0, help="read only this many filings and write no measure")
    args = p.parse_args(argv)
    contact = os.environ.get("AUTOPOIESIS_SEC_CONTACT", "").strip()
    if "@" not in contact or not contact.isprintable():
        raise SystemExit("AUTOPOIESIS_SEC_CONTACT is not set to an address; nothing was requested")
    rows = wanted(args.replay, args.phase, args.since)
    folder = args.replay / "sec-filing-words"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    jobs = list(dict.fromkeys((r["cik"], r["adsh"], r["form"], str(folder), contact) for r in rows))[:args.limit or None]
    done: Counter[str] = Counter()
    with ProcessPoolExecutor(WORKERS) as pool:
        for i, state in enumerate(pool.map(read, jobs, chunksize=4), 1):
            done[state] += 1
            if i % 500 == 0:
                print(f"{i} of {len(jobs)}: {dict(done)}", flush=True)
    if args.limit:
        print(json.dumps({"filings": len(jobs), **done}))
        return 0

    def counts(adsh: str) -> dict[str, int]:
        return dict(json.loads(gzip.decompress((folder / f"{adsh}.json.gz").read_bytes())))

    found = filings.text_measures(rows, counts)
    write_json_atomic(args.replay / args.out, found)
    digest = hashlib.sha256((args.replay / args.out).read_bytes()).hexdigest()[:12]
    print(json.dumps({"filings": len(jobs), **done, "tickers": len(found), "rows": sum(map(len, found.values())), "sha256": digest}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
