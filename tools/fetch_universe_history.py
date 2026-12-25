"""Fetch the large US listings of a past period as they were then, including those that later ended.

    python tools/fetch_universe_history.py --start 2016-01-04 --end 2021-07-30 --out DIR

`fetch_universe_bars.py` starts from the broker's asset list. For 2016-2019 that list lacks about half
of the large companies later acquired (TWX, AET, WFM, MON ...), and the merger records that fill the gap
from 2020 on are nearly empty before it. Measured 2026-12-25: 30 of 63 known exits were missing. The bars
do exist, so this asks the tape instead of the list. In January of each year every one- to four-letter
ticker is queried **as of that month**, together with the longer tickers the broker has ever listed; in
July, everything found so far. The largest names by dollar volume in any of those months are then fetched
as of that month. A ticker reused later therefore returns the company that held it then, and its bars stop
when the company did.

One company met under several tickers or months is stored once, under its latest ticker (`TICKER@YYYY-MM`
when another company already has the name). Writes `DIR-all` and `DIR-raw` in the format of
`fetch_universe_bars.py`: adjusted bars, and raw ones for the minimum-price rule. Exchange-traded products
are left out by the current directory, by the broker's names of closed ones, and by `CLOSED_ETPS`.
Research only; needs network and credentials.
"""

from __future__ import annotations

import argparse
import itertools
import json
import pathlib
import re
import string
import sys
import time
from collections.abc import Iterable, Iterator, Mapping, Sequence
from datetime import date, datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

from fetch_universe_bars import TICKER, fetch_etp_sources, set_digest

KEEP = 1200        # by dollar volume in the month; membership takes 500
PER_QUERY = 1000
PAGE = 10_000
#: Seconds between requests: half the account's 200 a minute, because the paper agent shares it.
PACE = 0.6
FUND_NAME = re.compile(r"\b(ETF|ETN|ETNS|FUND|TRUST UNITS|PROSHARES|DIREXION|IPATH|VELOCITYSHARES|ISHARES|SPDR|"
                       r"POWERSHARES|WISDOMTREE|VANECK|MICROSECTORS|INDEX SHARES|EXCHANGE.TRADED)\b", re.IGNORECASE)
#: Large exchange-traded products that closed or took another ticker, which neither source names.
CLOSED_ETPS = frozenset({"XIV", "TVIX", "VXX", "VXXB", "DGAZ", "UGAZ", "DWTI", "UWTI", "OIL", "OILNF", "UWT", "DWT", "CVOL",
                         "SPLG", "CSJ"})
#: Tickers a fund holds today that a company held in 2016-2021 (EMC, Newfield, Staples, Unilever ...). Read off
#: the tape on 2026-12-25: their as-of bars end inside the period, where a fund listed today trades through it.
#: iShares funds also stop on 2017-08-01, when they changed exchange, so the rule alone does not decide.
COMPANY_THEN = frozenset({"AAAP", "ARIA", "ARMH", "BITA", "BLOX", "BUFF", "CAM", "CSRA", "EMC", "EV", "GK", "GPT", "HF", "INVN",
                          "KEM", "NFX", "NMBL", "PCL", "SEMG", "SPLS", "THOR", "TIME", "TMH", "TSL", "ULTI", "UN", "USG", "WR"})


def months(start: str, end: str) -> list[str]:
    """Every January and July from `start`'s month to `end`'s, as YYYY-MM."""
    out = []
    for year in range(int(start[:4]), int(end[:4]) + 1):
        out += [m for m in (f"{year}-01", f"{year}-07") if start[:7] <= m <= end[:7]]
    return out


def short_tickers() -> list[str]:
    return ["".join(x) for n in range(1, 5) for x in itertools.product(string.ascii_uppercase, repeat=n)]


def pages(client, query: dict, *, tries: int = 6) -> Iterator[Mapping[str, list]]:
    token = None
    while True:
        for attempt in range(tries):
            time.sleep(PACE)
            try:
                page = client.data_get("/stocks/bars", {**query, **({"page_token": token} if token else {})}, api_version="v2")
                break
            except Exception as exc:  # the client raises its own APIError class
                if "too many requests" not in str(exc).lower() or attempt == tries - 1:
                    raise
                time.sleep(60)
        yield page.get("bars") or {}
        token = page.get("next_page_token")
        if not token:
            return


def dollar_volume(client, tickers: Sequence[str], month: str) -> dict[str, float]:
    """Dollar volume in `month` of whoever held each ticker then."""
    out: dict[str, float] = {}
    for i in range(0, len(tickers), PER_QUERY):
        query = {"symbols": ",".join(tickers[i:i + PER_QUERY]), "timeframe": "1Month", "start": f"{month}-01",
                 "end": f"{month}-28", "asof": f"{month}-28", "feed": "sip", "adjustment": "raw", "limit": PAGE}
        for bars in pages(client, query):
            for symbol, rows in bars.items():
                out[symbol] = out.get(symbol, 0.0) + sum(b["v"] * b.get("vw", b["c"]) for b in rows)
    return out


def daily(client, tickers: Sequence[str], month: str, start: str, end: str, adjustment: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for i in range(0, len(tickers), 100):
        query = {"symbols": ",".join(tickers[i:i + 100]), "timeframe": "1Day", "start": start, "end": end,
                 "asof": f"{month}-28", "feed": "sip", "adjustment": adjustment, "limit": PAGE}
        for bars in pages(client, query):
            for symbol, rows in bars.items():
                # A session with no trade is not a bar; the feed pads some ended names with them.
                out.setdefault(symbol, []).extend(b for b in rows if b["v"] > 0)
    return {s: rows for s, rows in out.items() if rows}


def companies(found: Mapping[tuple[str, str], list[dict]]) -> dict[str, tuple[str, str]]:
    """Stored name -> the (ticker, month) to keep for each distinct company.

    Two fetches are the same company when they agree on the share volume of at least half of the
    earlier one's Wednesdays. Exact volume does not repeat by chance in names this large."""
    owner: dict[tuple[str, float], int] = {}
    latest: dict[int, tuple[str, str]] = {}
    for n, key in enumerate(sorted(found, key=lambda k: (k[1], k[0]), reverse=True)):
        marks = [(b["t"][:10], float(b["v"])) for b in found[key] if date.fromisoformat(b["t"][:10]).weekday() == 2]
        votes: dict[int, int] = {}
        for m in marks:
            if m in owner:
                votes[owner[m]] = votes.get(owner[m], 0) + 1
        best = max(votes, key=lambda k: votes[k]) if votes else None
        who = best if best is not None and votes[best] >= max(1, len(marks) / 2) else n
        if who == n:
            latest[n] = key  # newest month first, so this is the company's last known ticker
        for m in marks:
            owner.setdefault(m, who)
    out: dict[str, tuple[str, str]] = {}
    for key in sorted(latest.values(), key=lambda k: (k[1], k[0]), reverse=True):
        out[key[0] if key[0] not in out else f"{key[0]}@{key[1]}"] = key
    return out


def is_fund(ticker: str, etps: frozenset[str] | set[str], names: Mapping[str, Iterable[str]]) -> bool:
    if ticker in COMPANY_THEN:
        return False
    known = list(names.get(ticker, ()))
    return ticker in etps or ticker in CLOSED_ETPS or (bool(known) and all(FUND_NAME.search(n) for n in known))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--out", type=pathlib.Path, required=True)
    args = parser.parse_args(argv)
    from autopoiesis.atomicio import narrow_private, write_json_atomic
    from autopoiesis.replay import ReplayBar, save_bars
    from autopoiesis.research.manifest import dataset_fingerprint
    from fetch_replay_bars import client_from_env

    cache = {a: args.out.with_name(f"{args.out.name}-{a}") for a in ("all", "raw")}
    if any(c.exists() for c in cache.values()):
        parser.error(f"{args.out}-all or -raw exists; a fetch never overwrites one")
    for c in cache.values():
        c.mkdir(parents=True)
        narrow_private(c, mode=0o700)
    client = client_from_env()
    etps, sources = fetch_etp_sources(cache["all"])
    assets = [a._raw for status in ("active", "inactive") for a in client.list_assets(status=status)]
    names: dict[str, list[str]] = {}
    for a in assets:
        names.setdefault(str(a["symbol"]), []).append(str(a.get("name") or ""))
    longer = sorted(s for s in names if TICKER.match(s) and (len(s) > 4 or "." in s))
    every = short_tickers() + longer
    seen: set[str] = set()
    picked: dict[str, list[str]] = {}
    for month in months(args.start, args.end):
        ask = every if month.endswith("-01") or not seen else sorted(seen | {t for t in every if len(t) <= 3} | set(longer))
        size = dollar_volume(client, ask, month)
        seen |= set(size)
        stocks = [s for s in sorted(size, key=lambda s: (-size[s], s)) if not is_fund(s, etps, names)]
        picked[month] = stocks[:KEEP]
        print(f"{month}: {len(size)} tickers traded, {len(size) - len(stocks)} funds left out, {len(picked[month])} kept", flush=True)
    found: dict[tuple[str, str], list[dict]] = {}
    for month, tickers in picked.items():
        for s, rows in daily(client, tickers, month, args.start, args.end, "all").items():
            found[(s, month)] = rows
        print(f"{month}: daily bars fetched", flush=True)
    keep = companies(found)
    raw: dict[str, list[dict]] = {}
    for month in picked:
        want = {key[0]: name for name, key in keep.items() if key[1] == month}
        for s, rows in (daily(client, sorted(want), month, args.start, args.end, "raw") if want else {}).items():
            raw[want[s]] = rows
    for kind, table in (("all", {name: found[key] for name, key in keep.items()}), ("raw", raw)):
        entries = {}
        for name, rows in sorted(table.items()):
            bars = [ReplayBar(timestamp=datetime.fromisoformat(b["t"].replace("Z", "+00:00")).astimezone(timezone.utc),
                              open=float(b["o"]), high=float(b["h"]), low=float(b["l"]), close=float(b["c"]),
                              volume=float(b["v"])) for b in rows]
            path = cache[kind] / f"{name}.json"
            save_bars(path, name, bars)
            path.chmod(0o600)
            entries[name] = {"bars": len(bars), "first": rows[0]["t"][:10], "last": rows[-1]["t"][:10],
                             "ticker": keep[name][0], "as_of": keep[name][1], "fingerprint": dataset_fingerprint(name, bars)}
        write_json_atomic(cache[kind] / "manifest.json", {
            "provenance": f"alpaca historical bars (feed sip, adjustment {kind}, 1Day), as of each month; not synthetic",
            "start": args.start, "end": args.end, "fetched_at": datetime.now(timezone.utc).isoformat(), "months": list(picked),
            "kept_a_month": KEEP, "fetches": len(found), "etp_filter": {"sources": sources}, "symbols": entries,
            "set_sha256": set_digest(entries, sources)})
        (cache[kind] / "manifest.json").chmod(0o600)
    ended = sum(1 for k in keep if found[keep[k]][-1]["t"][:10] < args.end)
    print(json.dumps({"companies": len(keep), "ended_before_the_last_session": ended, "raw": len(raw)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
