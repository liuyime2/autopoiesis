"""Fetch what the press, the lobbying register and the SEC publish for nothing, and write it by ticker and by the day it was known.

    python tools/fetch_public.py news --replay runtime/autopoiesis/replay        # GDELT's daily files; each is deleted once read
    python tools/fetch_public.py lobbying --replay runtime/autopoiesis/replay    # lda.gov, 15 requests a minute, about 8 hours
    python tools/fetch_public.py join --replay runtime/autopoiesis/replay        # no network: writes public.json

Kept of the news: how many articles, their tone, which companies they name. No text and no address. The tone is counted by GDELT
with fixed word lists, so no model that knows the future has read anything. How much is written about a company cannot be read from
these files: of articles with its name in their address they list Union Pacific in all and Bank of America in none (measured 2027-01-01).

A company is found by the name it filed under at the time (`sub.txt` of the SEC's sets), so one that failed later is there and one
renamed later is not found under its new name too early. A day without a file is missing and not a day without news.

Terms, read on 2027-01-01 before anything was fetched: GDELT allows any use and asks for a citation (https://www.gdeltproject.org/);
lda.gov allows it at this pace, and its Senate Office of Public Records cannot vouch for the data or analyses derived from these data
after the data have been retrieved from LDA.gov. No contact address is sent to either. Reads no price.
"""

from __future__ import annotations

import argparse
import functools
import gzip
import hashlib
import json
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]

from autopoiesis.atomicio import write_json_atomic
from autopoiesis.research import filings
from fetch_filings import LAST_DAY

AGENT = {"User-Agent": "research-client/1.0"}
GDELT = "https://data.gdeltproject.org/gkg/{}.gkg.csv.zip"
LDA = "https://lda.gov/api/v1/filings/?"
FIRST_DAY = "2016-10-01"
UNIVERSES = ("universe-2016-v2", "universe-2020-v2")
LARGEST = 1500       # by dollar volume: the companies that are judged
PAUSE = 4.1          # seconds between two requests to lda.gov, which allows 15 a minute
MOST_REPORTS = 3000  # a question with more answers asked for a word and not for a company: "ca" has 47,372
NAMED_FOR = 400      # days the name of the last report holds; a company that files nothing for longer is gone
TONE_DAYS, PEER_DAYS = 91, 364
MOST_NAMED = 5       # an article that names more companies than this is a list and links nobody
PEERS = 20
DELIVERED = 31       # days after the half month until its failed deliveries are surely out
REPORTED = 25        # days after the quarter until its lobbying reports are due, and five more
LEGAL = frozenset(["inc", "incorporated", "corp", "corporation", "co", "company", "ltd", "limited", "plc", "llc", "lp", "nv", "sa", "ag", "se", "new", "the", "de", "and"])
#: Names that are also a word, an exchange or a link under every article. They count only with "inc" or the like behind them.
ALONE = frozenset({"twitter", "nasdaq", "express", "visa"})
#: What may follow a company's name when it is still the same company: "AT&T SERVICES INC AND ITS AFFILIATES".
GOES_ON = frozenset(["services", "and", "its", "usa", "us", "holdings", "fka", "formerly", "aka", "dba", "on", "various", "subsidiaries", "affiliates", "company", "inc", "corp", "corporation", "llc"])


def _words(name: str) -> list[str]:
    """The words of a company's name without case, signs, "and" and legal form. Letters that stand alone stay so."""
    name = re.sub(r"[/\\][a-z ]{2,4}([/\\]|$)", " ", name.lower())
    words = [w for w in re.sub(r"[^a-z0-9]+", " ", name).split() if w != "and"]
    words = words[1:] if words[:1] == ["the"] else words
    while len(words) > 1 and words[-1] in LEGAL:
        words.pop()
    return words


def _joined(words: list[str]) -> str:
    """Letters that stand alone are written together: `j m smucker` is `jm smucker`, and `o reilly` is `oreilly`."""
    return re.sub(r"^o (?=\w{3})", "o", re.sub(r"\b(\w) (?=\w\b)", r"\1", " ".join(words)))


@functools.lru_cache(maxsize=1 << 20)
def norm(name: str) -> str:
    """The form names are compared in: `J.M. SMUCKER Co/OH` is `jm smucker` and `Procter & Gamble` is `procter gamble`, as GDELT writes it."""
    return _joined(_words(re.sub(r"['\u2019]", "", name)))


def spelled(name: str) -> tuple[str, ...]:
    """A name and what else it may be: without the "com" of an address, and turned round, since the SEC files people's names as `SCHWAB CHARLES CORP` and `HORTON D R INC`."""
    n, words = norm(name), _words(re.sub(r"['\u2019]", "", name))
    turned = _joined(words[1:] + words[:1]) if len(words) == 2 or (len(words) > 2 and max(map(len, words[1:])) == 1) else n
    return tuple(dict.fromkeys((n, n.removesuffix(" com"), turned)))


class Names:
    """Which company had which name and which tickers on a day."""

    def __init__(self, filed: Iterable[tuple[str, int, str, str]], held: Mapping[str, Iterable[str]]) -> None:
        """`filed`: ticker, company, day, name. `held`: month -> the tickers in the prices then."""
        rows: dict[str, list[tuple[str, int, str]]] = defaultdict(list)
        for ticker, cik, day, name in filed:
            rows[ticker].append((day, cik, name))
        self.filed = {t: sorted(r) for t, r in rows.items()}
        self.held = {m: sorted(t) for m, t in sorted(held.items())}

    def known(self, day: str) -> dict[str, tuple[int, str]]:
        """Ticker -> company and the name of its last report up to `day`."""
        months = [m for m in self.held if m <= day[:7]]
        out = {}
        for t in self.held[months[-1]] if months else ():
            rows = self.filed.get(t, [])
            i = bisect_right(rows, (day, float("inf"), "")) - 1
            if i >= 0 and (date.fromisoformat(day) - date.fromisoformat(rows[i][0])).days <= NAMED_FOR:
                out[t] = rows[i][1:]
        return out

    def companies(self, day: str) -> dict[str, int]:
        """Name -> company on `day`. A name that two companies have names neither, and what a name may also be gives way to one that is filed."""
        filed: dict[str, set[int]] = defaultdict(set)
        also: dict[str, set[int]] = defaultdict(set)
        for cik, name in self.known(day).values():
            first, *others = spelled(name)
            filed[first].add(cik)
            for n in others:
                also[n].add(cik)
        return {n: min(ciks) for n, ciks in (also | filed).items() if n and len(ciks) == 1}


def _names_filed(path: Path) -> list[tuple[str, str]]:
    with zipfile.ZipFile(path) as archive:
        return [(r["adsh"], r["name"]) for r in filings._rows(archive, "sub.txt")]


def read_reports(replay: Path, workers: int) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Every 10-K and 10-Q once for each ticker, up to the last design day, and the name it was filed under."""
    sets = sorted((replay / "sec-financial-statements").glob("*.zip"))
    with ProcessPoolExecutor(workers) as pool:
        name = {n: x for part in pool.map(_names_filed, sets) for n, x in part}
        rows = [r for part in pool.map(filings.read_index, sets) for r in part if r["filed"] <= LAST_DAY]
    return [r for r in filings.named(rows, filings.issuers(replay / "sec-insider-transactions")) if r["ticker"]], name


def read_names(replay: Path, reports: Iterable[Mapping[str, Any]], name: Mapping[str, str]) -> Names:
    held: dict[str, Any] = {}
    for u in UNIVERSES:
        held.update(json.loads((replay / f"{u}-all" / "manifest.json").read_text(encoding="utf-8"))["held"])
    return Names(((r["ticker"], r["cik"], r["filed"], name[r["adsh"]]) for r in reports), held)


def largest(replay: Path, held: Mapping[str, Iterable[str]]) -> set[str]:
    """Tickers that were among the `LARGEST` companies in some half year."""
    out: set[str] = set()
    for u in UNIVERSES:
        for month, volume in json.loads((replay / f"{u}-months.json").read_text(encoding="utf-8")).items():
            out |= set(sorted(set(held[month]) & volume.keys(), key=lambda t: (-volume[t], t))[:LARGEST])
    return out


# --- the news -------------------------------------------------------------------------------------

Article = tuple[int, float, list[str]]  # how many, their tone, the companies as written


def read_day(path: Path, wanted: set[str]) -> list[Article]:
    """The rows of one day that name a company. Tone is GDELT's share of positive words less that of negative ones."""
    out = []
    with zipfile.ZipFile(path) as archive, archive.open(archive.namelist()[0]) as f:
        at = {c: i for i, c in enumerate(f.readline().decode().rstrip("\n").split("\t"))}
        for line in f:
            cells = line.decode("utf-8", "replace").rstrip("\n").split("\t")
            if len(cells) == len(at) and cells[at["ORGANIZATIONS"]] and cells[at["TONE"]]:
                named = [x for x in cells[at["ORGANIZATIONS"]].split(";") if norm(x) in wanted]
                if named:
                    out.append((int(cells[at["NUMARTS"]]), round(float(cells[at["TONE"]].split(",")[0]), 3), named))
    return out


def _get(url: str, part: Path) -> bool:
    """False if there is no such file."""
    for wait in (5, 30, 120, 600):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=300) as reply, part.open("wb") as out:
                shutil.copyfileobj(reply, out)
            return True
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return False
            if e.code not in (429, 500, 502, 503, 504):
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            pass
        time.sleep(wait)
    raise RuntimeError(f"no reply from {url}")


_WANTED: set[str] = set()


def _day(job: tuple[str, Path]) -> tuple[str, int]:
    day, folder = job
    kept, part = folder / f"{day}.json.gz", folder / f"{day}.part"
    if kept.exists():
        return day, -1
    if not _get(GDELT.format(day.replace("-", "")), part):
        part.unlink(missing_ok=True)
        return day, 0
    rows = read_day(part, _WANTED)
    written = kept.with_suffix(".tmp")
    with gzip.open(written, "wt", encoding="utf-8") as f:
        json.dump(rows, f)
    written.replace(kept)
    part.unlink()
    return day, len(rows)


def days(first: str, last: str) -> Iterator[str]:
    d = date.fromisoformat(first)
    while d.isoformat() <= last:
        yield d.isoformat()
        d += timedelta(1)


def news(replay: Path, workers: int) -> dict[str, Any]:
    names = read_names(replay, *read_reports(replay, workers))
    _WANTED.update(n for rows in names.filed.values() for _, _, name in rows for n in spelled(name) if n)
    folder = replay / "gdelt-days"
    folder.mkdir(mode=0o700, exist_ok=True)
    missing = []
    with ProcessPoolExecutor(workers) as pool:  # forked, so that each has the names
        for i, (day, rows) in enumerate(pool.map(_day, [(d, folder) for d in days(FIRST_DAY, LAST_DAY)])):
            if rows == 0:
                missing.append(day)
            if i % 100 == 0:
                print(day, rows, flush=True)
    return {"days": len(list(folder.glob("*.json.gz"))), "no file": missing}


def companies_of(written: Iterable[str], known: Mapping[str, int]) -> set[int]:
    return {known[n] for x in written if (n := norm(x)) in known and not (n in ALONE and x.strip() == n)}


def count_day(rows: Iterable[Article], known: Mapping[str, int]) -> tuple[dict[int, tuple[int, float]], Counter[tuple[int, int]]]:
    """Company -> articles and the sum of their tone; and pairs of companies -> articles that name both."""
    told: dict[int, tuple[int, float]] = {}
    both: Counter[tuple[int, int]] = Counter()
    for many, tone, written in rows:
        who = sorted(companies_of(written, known))
        for c in who:
            n, t = told.get(c, (0, 0.0))
            told[c] = n + many, t + many * tone
        if len(who) <= MOST_NAMED:
            both.update({(a, b): many for i, a in enumerate(who) for b in who[i + 1:]})
    return told, both


def peers(both: Mapping[tuple[int, int], int]) -> dict[int, dict[int, float]]:
    """Company -> the `PEERS` it is most named with: articles on both over the root of those on each with somebody.
    Without the root a bank that rates everybody would be everybody's nearest, and over the other one's alone it would be whoever was named once."""
    total: Counter[int] = Counter()
    for (a, b), n in both.items():
        total[a] += n
        total[b] += n
    out: dict[int, dict[int, float]] = defaultdict(dict)
    for (a, b), n in both.items():
        out[a][b] = out[b][a] = n / (total[a] * total[b]) ** 0.5
    return {c: dict(sorted(w.items(), key=lambda x: (-x[1], x[0]))[:PEERS]) for c, w in out.items()}


_NAMES: Names


def _counted(path: Path) -> tuple[str, dict[int, tuple[int, float]], Counter[tuple[int, int]]]:
    day = path.name[:10]
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return (day, *count_day(json.load(f), _NAMES.companies(day)))


Rows = dict[str, list[tuple[str, dict[str, float]]]]


def weeks_of_news(counted: Iterable[tuple[str, dict[int, tuple[int, float]], Counter[tuple[int, int]]]], names: Names) -> tuple[Rows, Rows]:
    """Every Friday the tone of `TONE_DAYS`; every fourth one also the peers of `PEER_DAYS`. Dated the day after, when the file is out."""
    told: dict[str, dict[int, tuple[int, float]]] = {}
    both: dict[str, Counter[tuple[int, int]]] = {}
    out: Rows = defaultdict(list)
    linked: Rows = defaultdict(list)
    fridays = 0
    for day, one, pairs in counted:
        told[day], both[day] = one, pairs
        now = date.fromisoformat(day)
        if now.weekday() != 4:  # a Friday without a file writes nothing, and the week before goes on to count
            continue
        fridays += 1
        back = lambda n: (now - timedelta(n - 1)).isoformat()  # noqa: B023, E731
        for d in [d for d in told if d < back(PEER_DAYS)]:
            del told[d], both[d]
        known, tomorrow = names.known(day), (now + timedelta(1)).isoformat()
        season = [x for d, x in told.items() if d >= back(TONE_DAYS)]
        if 2 * len(season) < TONE_DAYS:
            continue
        ticker: dict[int, str] = {}
        for t, (cik, _) in known.items():
            n, s = (sum(x[cik][k] for x in season if cik in x) for k in (0, 1))
            tone: dict[str, float] = {"news_tone": round(s / n, 4)} if n else {}
            out[t].append((tomorrow, tone))  # an empty row ends the tone of the week before
            ticker.setdefault(cik, t)
        if fridays % 4 == 0:
            year: Counter[tuple[int, int]] = Counter()
            for x in both.values():
                year.update(x)
            near = peers({k: n for k, n in year.items() if k[0] in ticker and k[1] in ticker})
            for t, (cik, _) in known.items():
                if cik in near:
                    linked[t].append((tomorrow, {ticker[c]: round(w, 6) for c, w in near[cik].items()}))
    return dict(out), dict(linked)


# --- the lobbying register ------------------------------------------------------------------------

KEPT: dict[str, Callable[[Mapping[str, Any]], Any]] = {
    "posted": lambda r: r["dt_posted"][:10], "client": lambda r: r["client"]["name"], "by": lambda r: r["registrant"]["name"], "by_id": lambda r: r["registrant"]["id"],
    "year": lambda r: r["filing_year"], "period": lambda r: r["filing_period"], "kind": lambda r: r["filing_type"],
    "income": lambda r: r["income"], "expenses": lambda r: r["expenses"], "id": lambda r: r["filing_uuid"],
}


def asked(name: str) -> str:
    """What to ask the register, which looks for every word: without "and" and the "com" of an address, and without lone letters where a longer word is left."""
    words = [w for i, w in enumerate(_words(name)) if w != "and" and (w != "com" or not i)]
    return " ".join([w for w in words if len(w) > 1] if max(map(len, words), default=0) > 2 else words)


def lobbying(replay: Path, workers: int) -> dict[str, Any]:
    names = read_names(replay, *read_reports(replay, workers))
    questions = sorted({asked(name) for t in largest(replay, names.held) for day, _, name in names.filed.get(t, []) if day >= FIRST_DAY and norm(name)})
    folder = replay / "lda-clients"
    folder.mkdir(mode=0o700, exist_ok=True)
    print(f"{len(questions)} names to ask for, {sum(1 for _ in folder.glob('*.json'))} done", flush=True)
    found = 0
    for i, q in enumerate(questions):
        kept = folder / f"{hashlib.sha256(q.encode()).hexdigest()[:16]}.json"
        if kept.exists():
            continue
        url: str | None = LDA + urllib.parse.urlencode({"client_name": q, "filing_dt_posted_after": FIRST_DAY, "filing_dt_posted_before": LAST_DAY, "ordering": "dt_posted", "page_size": 25})
        rows: list[dict[str, Any]] = []
        while url:
            time.sleep(PAUSE)
            if not _get(url, folder / "reply.part"):
                raise RuntimeError(f"the register does not know {url}")
            reply = json.loads((folder / "reply.part").read_text(encoding="utf-8"))
            rows += [{k: f(r) for k, f in KEPT.items()} for r in reply["results"]]
            url = reply["next"] if reply["count"] <= MOST_REPORTS else None
        write_json_atomic(kept, {"asked": q, "on": date.today().isoformat(), "count": reply["count"], "rows": rows}, indent=None)
        found += bool(rows)
        if i % 100 == 0:
            print(i, q, len(rows), flush=True)
    (folder / "reply.part").unlink(missing_ok=True)
    return {"asked": len(questions), "new with reports": found}


def same_client(client: str, name: str) -> bool:
    """Is this client that company? A lobbyist that works through another says so: `SMITH LLC ON BEHALF OF ACME`."""
    c = norm(re.split(r"\bon behalf of\b|\bobo\b", client.lower())[-1])
    return any(c == n or (c.startswith(n + " ") and c[len(n) + 1:].split()[0] in GOES_ON) for n in spelled(name))


def spent(rows: Iterable[Mapping[str, Any]], quarter: tuple[int, int], day: str) -> float:
    """Dollars a company paid to lobby in the four quarters up to `quarter`, by reports posted up to `day`. What it reports itself includes what it paid to others."""
    last: dict[tuple[int, int, int], tuple[str, float, bool]] = {}
    for r in rows:
        q = (int(r["year"]), ("first_quarter", "second_quarter", "third_quarter", "fourth_quarter").index(r["period"]) + 1) if r["period"].endswith("_quarter") else None
        if q and 0 <= (quarter[0] - q[0]) * 4 + quarter[1] - q[1] < 4 and r["posted"] <= day:
            own = r["expenses"] is not None
            key = (*q, r["by_id"])
            if key not in last or last[key][0] <= r["posted"]:  # an amendment takes the place of the report
                last[key] = r["posted"], float(r["expenses"] or r["income"] or 0), own
    itself, others = Counter[tuple[int, int]](), Counter[tuple[int, int]]()
    for (y, n, _), (_, dollars, by_itself) in last.items():
        (itself if by_itself else others)[y, n] += dollars  # type: ignore[assignment]  # dollars, not a count
    return float(sum(max(itself[q], others[q]) for q in itself.keys() | others.keys()))


def quarters() -> Iterator[tuple[tuple[int, int], str]]:
    """Each quarter and the day its reports count as known."""
    for y in range(2017, 2026):
        for q, end in enumerate((f"{y}-03-31", f"{y}-06-30", f"{y}-09-30", f"{y}-12-31"), 1):
            day = (date.fromisoformat(end) + timedelta(REPORTED)).isoformat()
            if day <= LAST_DAY:
                yield (y, q), day


def read_lobbying(folder: Path, names: Names) -> Rows:
    """What was not asked, or not answered in full, is missing and not zero."""
    told = {r["asked"]: r["rows"] for p in folder.glob("*.json") for r in [json.loads(p.read_text(encoding="utf-8"))] if len(r["rows"]) == r["count"]}
    out: Rows = defaultdict(list)
    for quarter, day in quarters():
        for t, (_, name) in names.known(day).items():
            if (q := asked(name)) in told:
                mine = [r for r in told[q] if same_client(r["client"], name)]
                out[t].append((day, {"lobbying": spent(mine, quarter, day)}))
    return dict(out)


# --- from files of the SEC that are here already --------------------------------------------------


def half_month(path: Path) -> tuple[str, dict[str, float]]:
    """The day a list of failed deliveries counts as known, and ticker -> dollars that failed, on average a day."""
    m = re.match(r"cnsfails(\d{4})(\d\d)([ab])", path.name)
    if m is None:
        raise SystemExit(f"a list with an unknown name: {path.name!r}")
    first = date(int(m[1]), int(m[2]), 1)
    end = first.replace(day=15) if m[3] == "a" else (first + timedelta(32)).replace(day=1) - timedelta(1)
    dollars: dict[str, float] = defaultdict(float)
    settled, unpriced = set(), set()
    with zipfile.ZipFile(path) as archive:
        for line in archive.read(archive.namelist()[0]).decode("latin-1").splitlines()[1:]:
            cells = [x.strip() for x in line.split("|")]
            if len(cells) == 6 and len(cells[0]) == 8 and cells[3].isdigit():
                settled.add(cells[0])
                try:
                    dollars[cells[2]] += int(cells[3]) * float(cells[5])
                except ValueError:  # "." for a price nobody knows
                    unpriced.add(cells[2])
    return (end + timedelta(DELIVERED)).isoformat(), {t: round(x / len(settled), 2) for t, x in dollars.items() if t and t not in unpriced} | dict.fromkeys(unpriced - {""}, float("nan"))


def read_deliveries(lists: Iterable[tuple[str, dict[str, float]]], names: Names) -> Rows:
    """A share that is not on the list had none: the list is of all balances above zero."""
    out: Rows = defaultdict(list)
    for day, dollars in sorted(lists, key=lambda x: x[0]):
        months = [m for m in names.held if m <= day[:7]]
        for t in names.held[months[-1]] if day <= LAST_DAY and months else ():
            if (x := dollars.get(t, 0.0)) == x:
                out[t].append((day, {"failed_dollars": x}))
    return dict(out)


def read_lateness(reports: Iterable[Mapping[str, Any]]) -> Rows:
    """Days from the end of its quarter until a report was filed, less those of the same report a year before."""
    took: dict[tuple[int, str, str], int] = {}
    out: Rows = defaultdict(list)
    for r in sorted(reports, key=lambda r: r["filed"]):
        y, m = int(r["month"][:4]), int(r["month"][4:])
        end = (date(y, m, 1) + timedelta(32)).replace(day=1) - timedelta(1)
        mine = (date.fromisoformat(r["filed"]) - end).days
        took.setdefault((r["cik"], r["form"], r["month"]), mine)
        before = took.get((r["cik"], r["form"], filings.month_back(r["month"], 12)))
        if before is not None:
            out[r["ticker"]].append((r["filed"], {"filed_later": float(mine - before)}))
    return dict(out)


def join(replay: Path, workers: int) -> dict[str, Any]:
    global _NAMES
    reports, name = read_reports(replay, workers)
    _NAMES = names = read_names(replay, reports, name)
    with ProcessPoolExecutor(workers) as pool:
        told, linked = weeks_of_news(pool.map(_counted, sorted((replay / "gdelt-days").glob("*.json.gz")), chunksize=8), names)
        lists = list(pool.map(half_month, sorted((replay / "sec-failed-deliveries").glob("*.zip"))))
    out = {"news": told, "peers": linked, "lobbying": read_lobbying(replay / "lda-clients", names), "deliveries": read_deliveries(lists, names), "lateness": read_lateness(reports)}
    write_json_atomic(replay / "public.json", out, indent=None)
    return {k: {"tickers": len(v), "rows": sum(map(len, v.values()))} for k, v in out.items()} | {"sha256": hashlib.sha256((replay / "public.json").read_bytes()).hexdigest()[:12]}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("what", choices=("news", "lobbying", "join"))
    p.add_argument("--replay", type=Path, default=ROOT / "runtime" / "autopoiesis" / "replay")
    p.add_argument("--workers", type=int, default=12)
    args = p.parse_args(argv)
    print(json.dumps({"news": news, "lobbying": lobbying, "join": join}[args.what](args.replay, args.workers)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
