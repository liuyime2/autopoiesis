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
when another company already has the name), with the days around that month that are its own: the broker joins
to a company that ended the prices of whoever took its ticker later. Writes `DIR-all` and `DIR-raw` in the format of
`fetch_universe_bars.py`: adjusted bars, and raw ones for the minimum-price rule. The raw ones say which company
is which and on which days it traded, because the broker's adjusted volume rounds to nothing after a large
reverse split; `adjusted` also takes out adjustments that cannot be right and the manifest lists them.
Exchange-traded products are left out by the current directory, by the broker's names of closed ones, and by
`CLOSED_ETPS` and `FUND_THEN`.
Research only; needs network and credentials.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import pathlib
import re
import string
import sys
import time
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from datetime import date, datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

import requests

from fetch_universe_bars import ETP_SOURCES, TICKER, fetch_etp_sources, set_digest

HOLE = 30          # calendar days without a trade after which a ticker's bars are no longer taken for the same shares
KEEP = 1200        # by dollar volume in the month; membership takes 500, and `--keep` is for more
PER_QUERY = 1000
PAGE = 10_000
#: Seconds between requests: half the account's 200 a minute, because the paper agent shares it.
PACE = 0.6
FUND_NAME = re.compile(r"\b(ETF|ETN|ETNS|FUND|TRUST UNITS|PROSHARES|DIREXION|IPATH|VELOCITYSHARES|ISHARES|SPDR|"
                       r"POWERSHARES|WISDOMTREE|VANECK|MICROSECTORS|INDEX SHARES|EXCHANGE.TRADED)\b", re.IGNORECASE)
#: Large exchange-traded products that closed or took another ticker, which neither source names.
CLOSED_ETPS = frozenset({"XIV", "TVIX", "VXX", "VXXB", "DGAZ", "UGAZ", "DWTI", "UWTI", "OIL", "OILNF", "UWT", "DWT", "CVOL",
                         "SPLG", "CSJ",
                         # 2020-2025, found on 2026-12-30 by how they move: matured bond funds, Russia, a bitcoin fund, a four-times note, index funds.
                         *(f"BSC{x}" for x in "KLMNOPQ"), *(f"BSJ{x}" for x in "KLMNOPQ"), *(f"IBD{x}" for x in "LMNOPQR"),
                         *(f"IBT{x}" for x in "ABDEFG"), *(f"IBH{x}" for x in "ABCDEF"), *(f"IBM{x}" for x in "IJKLMN"), "CLTL", "RSX", "RSXJ",
                         "ARKB", "XXXX", "BTF", "ESIX", "JKH", "JKK", "RCD", "RGI", "RDMX", "SFYX", "SLY", "STRV"})
#: A fund that held, in that month, a ticker a company holds now (Roundhill's metaverse fund before Facebook took the name).
FUND_THEN = frozenset({("META", "2021-07"), ("META", "2022-01")})
#: Tickers a fund holds today that a company held in 2016-2021 (EMC, Newfield, Staples, Unilever ...). Read off
#: the tape on 2026-12-25: their as-of bars end inside the period, where a fund listed today trades through it.
#: iShares funds also stop on 2017-08-01, when they changed exchange, so the rule alone does not decide.
COMPANY_THEN = frozenset({"AAAP", "ARIA", "ARMH", "BITA", "BLOX", "BUFF", "CAM", "CSRA", "EMC", "EV", "GK", "GPT", "HF", "INVN",
                          "KEM", "NFX", "NMBL", "PCL", "SEMG", "SPLS", "THOR", "TIME", "TMH", "TSL", "ULTI", "UN", "USG", "WR",
                          # 2020-2025, read off the lists of `--months-only` on 2026-12-30: Ansys, Six Flags, SmileDirect, Golden Ocean ...
                          "ANSS", "SIX", "SDC", "GOGL", "BRKL", "MIC", "ATHX", "ACOR", "ATC", "CIR", "DICE", "MGOL", "SPAQ"})

#: The first day of other shares under the same ticker with no day between: new ones after a bankruptcy, or what a company left behind when it was
#: bought, split or renamed (Whiting and Wolfspeed; Biohaven, Brookfield, Alcoa, Arconic, Fox, Aaron's; Under Armour's class C; Aquabounty before it
#: was listed). No holder of the old ones made these moves.
OTHER_SHARES = frozenset({("UA", "2016-04-08"), ("AA", "2016-11-01"), ("AQB", "2017-01-19"), ("FOXA", "2019-03-19"), ("FOX", "2019-03-19"),
                          ("ARNC", "2020-04-01"), ("WLL", "2020-09-02"), ("AAN", "2020-12-01"), ("BHVN", "2022-10-04"), ("BAM", "2022-12-12"),
                          ("WOLF", "2025-09-29")})
#: Days on which holders got something the broker did not count, or counted wrongly: another company's shares, more of the same, rights; and
#: Nordstrom's wrong close of 2018-03-26. -53% for SYNNEX when it gave out Concentrix, -90% for U-Haul, -50% for British American Tobacco's split.
#: Read on 2026-12-30 off the broker's list of spin-offs (nearly empty before 2020), a list of known ones, and large gaps with little trade. No move
#: stands for them. A renamed company is under both tickers.
GIVEN_OUT = frozenset((ticker, day) for day, tickers in {
    "2016-03-14": "MT ITGR", "2016-05-02": "CYH", "2016-05-31": "CCE CCEP", "2016-06-02": "IDT", "2016-06-17": "BTX", "2016-06-21": "LBTYA LBTYB LBTYK",
    "2016-10-03": "RRD", "2016-10-31": "JCI", "2016-11-01": "YUM", "2017-01-03": "XRX", "2017-02-14": "BTI", "2017-05-15": "ASH", "2017-05-19": "SBGL SBSW",
    "2017-05-30": "SLGN", "2017-10-02": "FNF", "2017-11-29": "CNX", "2017-12-05": "DLPH APTV", "2018-03-26": "JWN", "2018-03-27": "JWN IDT",
    "2018-05-01": "PNR", "2018-05-30": "LQ", "2018-06-01": "WYN WYND TNL SRC", "2018-07-02": "ALV DDR SITC", "2018-09-17": "KLXI", "2018-11-01": "TRN",
    "2018-11-27": "TRI", "2018-12-03": "BGCP BGC", "2019-01-02": "NTGR", "2019-04-01": "BBD", "2019-04-09": "NVS", "2019-06-03": "DWDP DD",
    "2019-06-28": "KAR", "2020-03-31": "BIP", "2020-04-20": "MSG MSGS", "2020-07-01": "IAC", "2020-07-30": "BEP", "2020-08-27": "SPWR",
    "2020-11-03": "AIV", "2020-12-01": "SNX", "2020-12-15": "AIV", "2021-02-26": "QRTEA QVCA QVCGA", "2021-05-25": "IAC", "2021-08-02": "XPO",
    "2021-10-04": "ITUB", "2021-10-05": "RXN ZWS", "2021-10-08": "JCOM ZD", "2022-01-03": "CNHI CNH", "2022-07-22": "GSK", "2022-11-10": "UHAL",
    "2023-10-17": "NCR VYX", "2024-04-18": "GGB"}.items() for ticker in tickers.split())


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
                limited = "too many requests" in str(exc).lower()
                if not (limited or isinstance(exc, (requests.ConnectionError, requests.Timeout))) or attempt == tries - 1:
                    raise
                time.sleep(60 if limited else 5 * (attempt + 1))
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


def stopped(client, tickers: Sequence[str], month: str, end: str) -> list[str]:
    """Those whose holder in `month` no longer trades in the month of `end`."""
    going: set[str] = set()
    for i in range(0, len(tickers), PER_QUERY):
        query = {"symbols": ",".join(tickers[i:i + PER_QUERY]), "timeframe": "1Month", "start": f"{end[:7]}-01", "end": end,
                 "asof": f"{month}-28", "feed": "sip", "adjustment": "raw", "limit": PAGE}
        for bars in pages(client, query):
            going |= {s for s, rows in bars.items() if any(b["v"] > 0 for b in rows)}
    return [s for s in tickers if s not in going]


def daily(client, tickers: Sequence[str], month: str, start: str, end: str, adjustment: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for i in range(0, len(tickers), 100):
        query = {"symbols": ",".join(tickers[i:i + 100]), "timeframe": "1Day", "start": start, "end": end,
                 "asof": f"{month}-28", "feed": "sip", "adjustment": adjustment, "limit": PAGE}
        for bars in pages(client, query):
            for symbol, rows in bars.items():
                out.setdefault(symbol, []).extend(rows)
    return out


def traded(bars: Mapping[str, list[dict]]) -> dict[str, list[dict]]:
    """Raw bars without the sessions with no trade, with which the feed pads some ended names."""
    return {s: kept for s, rows in bars.items() if (kept := [b for b in rows if b["v"] > 0])}


def adjusted(rows: Sequence[dict], raw: Sequence[dict], given: Collection[str] = ()) -> tuple[list[dict], list[list]]:
    """The adjusted bars of the sessions in `raw`, and the days whose adjustment was taken out: [day, adjusted move, raw move].

    Measured 2026-12-30: the broker applies some splits and spin-offs twice or the wrong way round (Novartis -82% on
    2019-04-09, Raytheon -71% on 2020-04-03, Santander +59% on 2020-11-12). Where the adjustment changes a day by more
    than a fifth and still leaves a move of more than a fifth, the raw move stands; where that also jumped, no move does.
    A reverse split by a whole or half number is left alone, because companies in trouble do them and do fall that much.
    On the days `given` no move stands (`GIVEN_OUT`). Volume is what gives the dollars traded, since the broker's own is rounded."""
    then = {b["t"][:10]: b for b in raw}
    out = [dict(b) for b in rows if b["t"][:10] in then]
    taken: list[list] = []
    scale = 1.0
    for i in range(len(out) - 1, -1, -1):
        b, r = out[i], then[out[i]["t"][:10]]
        b["v"] = r["v"] * r["c"] / b["c"]
        close = b["c"]
        for k in "ohlc":
            b[k] *= scale
        b["v"] /= scale
        if i:
            before = out[i - 1]
            move, plain = math.log(close / before["c"]), math.log(r["c"] / then[before["t"][:10]]["c"])
            times = math.exp(plain - move)
            whole = plain > 0 and times > 1.9 and abs(times - round(2 * times) / 2) < 0.02 * times
            gift = b["t"][:10] in given
            if gift or (abs(move - plain) > 0.2 and abs(move) > 0.2 and not whole):
                scale *= math.exp(move - (plain if abs(plain) < 0.3 and not gift else 0.0))
                taken.append([b["t"][:10], round(math.expm1(move), 3), round(math.expm1(plain), 3)])
    return out, taken[::-1]


def same(rows: Sequence[dict], owner: Mapping[tuple[str, float], str]) -> str | None:
    """The stored company that has the share volume of at least half of these days. Exact volume does not repeat by chance in names this large."""
    votes = Counter(owner[d] for b in rows if (d := (b["t"][:10], float(b["v"]))) in owner)
    name, n = votes.most_common(1)[0] if votes else ("", 0)
    return name if n and n >= len(rows) / 2 else None


def own(rows: Sequence[dict], month: str, owner: Mapping[tuple[str, float], str], ticker: str = "") -> list[dict]:
    """The unbroken run of days around `month` that no stored company has.

    Measured 2026-12-30: 17 companies large enough to be chosen had another's prices joined on after a hole. SunPower failed
    in 2024 and "rose" 1,227% when a new company took SPWR; Gulfport's old shares "became" its new ones at 526 times the price."""
    at = [owner.get((b["t"][:10], float(b["v"]))) for b in rows]
    others = {name for name, n in Counter(x for x in at if x).items() if n >= 5}  # fewer is chance, in names that trade little
    here = [i for i, b in enumerate(rows) if b["t"][:7] == month and at[i] not in others]
    if not here:
        return []
    day = [date.fromisoformat(b["t"][:10]) for b in rows]
    joined = lambda i: (day[i] - day[i - 1]).days <= HOLE and (ticker, rows[i]["t"][:10]) not in OTHER_SHARES  # noqa: E731
    first = last = here[0]
    while first > 0 and at[first - 1] not in others and joined(first):
        first -= 1
    while last < len(rows) - 1 and at[last + 1] not in others and joined(last + 1):
        last += 1
    return list(rows[first:last + 1])


def collect(client, picked: Mapping[str, Sequence[str]], funds: Mapping[str, Sequence[str]], start: str, end: str) -> tuple[
        dict[str, tuple[str, str]], dict[str, list[dict]], dict[str, dict[str, str]], dict[str, list[str]]]:
    """Stored name -> the (ticker, month) it is asked for by; its raw bars; month -> ticker -> the stored name that held it, so that
    what a company filed under an earlier ticker is not lost or given to who has the ticker now; and what `own` cut: [first, last] bar before.

    Newest month first, so that a company has its last ticker. `funds` were left out of `picked` because a fund has the ticker now; they
    are only looked up, for a company that has since taken another ticker (Facebook, whose FB went to a fund in 2025)."""
    keep: dict[str, tuple[str, str]] = {}
    raw: dict[str, list[dict]] = {}
    held: dict[str, dict[str, str]] = {}
    cut: dict[str, list[str]] = {}
    owner: dict[tuple[str, float], str] = {}
    for month in sorted(picked, reverse=True):
        sample = traded(daily(client, [*picked[month], *funds[month]], month, max(start, f"{month}-01"), min(end, f"{month}-31"), "raw"))
        held[month] = {t: name for t, rows in sample.items() if (name := same(rows, owner))}
        new = [t for t in picked[month] if t in sample and t not in held[month]]
        for t, rows in sorted(traded(daily(client, new, month, start, end, "raw")).items()):
            name = same(sample[t], owner)
            if name is None and (mine := own(rows, month, owner, t)):
                name = t if t not in keep else f"{t}@{month}"
                keep[name], raw[name] = (t, month), mine
                owner.update({(b["t"][:10], float(b["v"])): name for b in mine})
                if len(mine) < len(rows):
                    cut[name] = [rows[0]["t"][:10], rows[-1]["t"][:10]]
            if name:
                held[month][t] = name
        print(f"{month}: raw bars of {len(new)} companies not met in a later month", flush=True)
    return keep, raw, held, cut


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
    parser.add_argument("--months-only", action="store_true", help="stop after the monthly lists, so that the tickers they doubt can be read first")
    parser.add_argument("--keep", type=int, default=KEEP, help="companies a month, by dollar volume; about twice the members")
    args = parser.parse_args(argv)
    from autopoiesis.atomicio import narrow_private, write_json_atomic
    from autopoiesis.replay import ReplayBar, save_bars
    from autopoiesis.research.manifest import dataset_fingerprint
    from fetch_replay_bars import client_from_env

    cache = {a: args.out.with_name(f"{args.out.name}-{a}") for a in ("all", "raw")}
    if any(c.exists() for c in cache.values()):
        parser.error(f"{args.out}-all or -raw exists; a fetch never overwrites one")
    client = client_from_env()
    etps, sources = fetch_etp_sources(args.out.parent)
    assets = [a._raw for status in ("active", "inactive") for a in client.list_assets(status=status)]
    names: dict[str, list[str]] = {}
    for a in assets:
        names.setdefault(str(a["symbol"]), []).append(str(a.get("name") or ""))
    longer = sorted(s for s in names if TICKER.match(s) and (len(s) > 4 or "." in s))
    every = short_tickers() + longer
    sizes = args.out.with_name(f"{args.out.name}-months.json")  # what traded in each month, kept so that a second run need not ask again
    known = json.loads(sizes.read_text(encoding="utf-8")) if sizes.exists() else {}
    seen: set[str] = set()
    picked: dict[str, list[str]] = {}
    funds: dict[str, list[str]] = {}
    for month in months(args.start, args.end):
        ask = every if month.endswith("-01") or not seen else sorted(seen | {t for t in every if len(t) <= 3} | set(longer))
        if month not in known:
            known[month] = dollar_volume(client, ask, month)
            write_json_atomic(sizes, known)
        size = known[month]
        seen |= set(size)
        stocks = [s for s in sorted(size, key=lambda s: (-size[s], s)) if not is_fund(s, etps, names) and (s, month) not in FUND_THEN]
        picked[month] = stocks[:args.keep]
        funds[month] = [s for s in sorted(size, key=lambda s: -size[s])[:args.keep] if s in etps and s not in COMPANY_THEN]
        if ended := stopped(client, funds[month], month, args.end):
            print(f"{month}: left out as funds, but they stopped trading before {args.end}, so perhaps a company held the ticker: {' '.join(ended)}")
        print(f"{month}: {len(size)} tickers traded, {len(size) - len(stocks)} funds left out, {len(picked[month])} kept", flush=True)
    if args.months_only:
        return 0
    for c in cache.values():
        c.mkdir(parents=True)
        narrow_private(c, mode=0o700)
        for name in ETP_SOURCES if c == cache["all"] else ():
            (sizes.with_name(name)).replace(c / name)
    keep, raw, held, cut = collect(client, picked, funds, args.start, args.end)
    whole: dict[str, list[dict]] = {}
    taken: dict[str, list[list]] = {}
    for month in picked:
        want = {key[0]: name for name, key in keep.items() if key[1] == month}
        for s, rows in (daily(client, sorted(want), month, args.start, args.end, "all") if want else {}).items():
            whole[want[s]], doubtful = adjusted(rows, raw[want[s]], {d for t, d in GIVEN_OUT if t == s})
            if doubtful:
                taken[want[s]] = doubtful
        print(f"{month}: adjusted bars fetched", flush=True)
    if lost := sorted(s for s in keep if not whole.get(s)):
        print(f"no adjusted bars, so left out: {' '.join(lost)}")
        keep = {s: key for s, key in keep.items() if s not in lost}
    for kind, table in (("all", {s: whole[s] for s in keep}), ("raw", {s: raw[s] for s in keep})):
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
            "kept_a_month": args.keep, "cut": cut, "etp_filter": {"sources": sources}, "held": held,
            "adjustments_taken_out": taken if kind == "all" else {}, "symbols": entries,
            "set_sha256": set_digest(entries, sources)})
        (cache[kind] / "manifest.json").chmod(0o600)
    gone = sum(1 for k in keep if raw[k][-1]["t"][:10] < args.end)
    print(json.dumps({"companies": len(keep), "ended_before_the_last_session": gone, "cut": len(cut), "adjustments_taken_out": sum(map(len, taken.values()))}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
