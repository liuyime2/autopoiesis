"""Check the 2016-2021 company data without a return and without the code that made it.

    python recount.py <replay folder>

Works the measures of random filings and reports out again from the raw SEC files with separate code, lists the filings least like the
year before, looks for page markup counted as words, and gives coverage by year. Prints no filing text and no return.
"""
import gzip, json, math, random, re, subprocess, sys
from collections import Counter, defaultdict
from pathlib import Path

R = Path(sys.argv[1])
rnd = random.Random(20261228)
load = lambda n: json.loads((R / n).read_text())  # noqa: E731
acc, txt, ins = load("filings-2016.json"), load("filing-texts-2016.json"), load("insiders-2016.json")
members = set(txt)
zips = sorted((R / "sec-financial-statements").glob("*.zip"))
zips = [z for z in zips if "2015" <= re.search(r"\d{4}q\d", z.name)[0] <= "2021q3"]


def table(z, name, keep=None):
    p = subprocess.Popen(["unzip", "-p", str(z), name], stdout=subprocess.PIPE, text=True, errors="replace")
    head = next(p.stdout).rstrip("\n").split("\t")
    for line in p.stdout:
        if keep is None or keep.search(line):
            yield dict(zip(head, line.rstrip("\n").split("\t")))
    p.wait()


subs = {}
for z in zips:
    for r in table(z, "sub.txt"):
        if r["form"] in ("10-K", "10-Q") and r["period"] and r["filed"]:
            r["zip"] = z
            subs[r["adsh"]] = r
tick = lambda r: (re.match(r"([a-z.]{1,6})-\d{8}", r.get("instance", "").lower()) or [None, ""])[1].upper()  # noqa: E731
print(len(zips), "quarters,", len(subs), "10-K and 10-Q filings")

# --- accounts: 150 companies among the members, every filing of theirs
chosen = set(rnd.sample(sorted(members & set(acc)), 150))
ciks = {r["cik"] for r in subs.values() if tick(r) in chosen}
mine = {a: r for a, r in subs.items() if r["cik"] in ciks}
CF = ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"]
NI, TA = ["NetIncomeLoss", "ProfitLoss"], ["Assets"]
rx = re.compile("\t(" + "|".join(CF + NI + TA) + ")\t")
val = defaultdict(dict)
for z in zips:
    for r in table(z, "num.txt", rx):
        if r["adsh"] in mine and r["uom"] == "USD" and r["value"] and not r.get("coreg") and not r.get("segments"):
            val[r["adsh"]][r["tag"], r["ddate"][:6], r["qtrs"]] = float(r["value"])


def back(m, k):
    y, mo = int(m[:4]), int(m[4:]) - k
    while mo < 1:
        y, mo = y - 1, mo + 12
    return f"{y}{mo:02d}"


def first(v, tags, m, q):
    for t in tags:
        if (t, m, str(q)) in v:
            return v[t, m, str(q)]


def year_to(cik, tags, m, day, depth=0):
    """Twelve months to `m` as known on `day`, from that period's own filings, worked backwards."""
    found = None
    for a in by[cik, m]:
        if mine[a]["filed"] > day:
            continue
        for q in (4, 3, 2, 1):
            x = first(val[a], tags, m, q)
            if x is None:
                continue
            if q == 4:
                found = x
            else:
                old = first(val[a], tags, back(m, 12), q)
                full = year_to(cik, tags, back(m, 3 * q), mine[a]["filed"], depth + 1) if depth < 3 else None
                if old is not None and full is not None:
                    found = full + x - old
            break
    return found


by = defaultdict(list)
for a, r in sorted(mine.items(), key=lambda kv: (kv[1]["filed"], kv[1]["period"])):
    by[r["cik"], r["period"][:6]].append(a)
tally = Counter()
off = []
for a, r in mine.items():
    t = tick(r)
    if t not in chosen:
        continue
    day = f"{r['filed'][:4]}-{r['filed'][4:6]}-{r['filed'][6:]}"
    m, assets = r["period"][:6], first(val[a], TA, r["period"][:6], 0)
    rows = [x for d, x in acc[t] if d == day]
    if len([1 for b in mine.values() if tick(b) == t and b["filed"] == r["filed"]]) > 1:
        tally["two filings that day, left out"] += 1
        continue
    want = {}
    if assets and assets > 0:
        c, n, b = year_to(r["cik"], CF, m, r["filed"]), year_to(r["cik"], NI, m, r["filed"]), year_to(r["cik"], NI, back(m, 12), r["filed"])
        if c is not None:
            want["cash_profit"] = c / assets
            if n is not None:
                want["accruals"] = (n - c) / assets
        if n is not None and b is not None:
            want["profit_change"] = (n - b) / assets
    got = rows[0] if rows else {}
    for k in ("cash_profit", "accruals", "profit_change"):
        if (k in got) != (k in want):
            tally[k, "only in the file" if k in got else "only in the recount"] += 1
            off.append((t, day, k, got.get(k), want.get(k)))
        elif k in got:
            same = math.isclose(got[k], want[k], rel_tol=1e-6, abs_tol=1e-9)
            tally[k, "same" if same else "DIFFERENT"] += 1
            if not same:
                off.append((t, day, k, got[k], want[k]))
print("accounts, 150 companies:", dict(tally))
print("  first that differ:", off[:12])

# --- texts: 300 pairs
words = lambda a: Counter(json.loads(gzip.decompress((R / "sec-filing-words" / f"{a}.json.gz").read_bytes())))  # noqa: E731
name = defaultdict(list)
for a, r in subs.items():
    name[tick(r), r["filed"]].append(a)
company = defaultdict(list)
for a, r in subs.items():
    company[r["cik"], r["form"]].append(a)
pairs = [(t, d, x["text_same"]) for t, rows in txt.items() for d, x in rows]


def prior(a):
    r = subs[a]
    for k in (12, 11, 13):
        c = sorted((subs[b]["filed"], b) for b in company[r["cik"], r["form"]]
                   if subs[b]["period"][:6] == back(r["period"][:6], k) and subs[b]["filed"] >= "20150701")  # the first day that was downloaded
        if c:
            return c[0][1]


same = miss = 0
for t, d, x in rnd.sample(pairs, 300):
    ok = False
    for a in name[t, d.replace("-", "")]:
        b = prior(a)
        if b:
            u, v = words(a), words(b)
            keys = sorted(set(u) | set(v))
            p, q = [u[k] for k in keys], [v[k] for k in keys]
            cos = math.fsum(i * j for i, j in zip(p, q)) / math.hypot(*p) / math.hypot(*q)
            ok = ok or abs(cos - x) < 1e-9
    same, miss = same + ok, miss + (not ok)
print(f"texts, 300 filings: {same} the same, {miss} not")
print("least alike:", [(t, d, round(x, 3)) for t, d, x in sorted(pairs, key=lambda p: p[2])[:25]])
MARK = ("px", "serif", "nbsp", "xbrli", "rgb", "href", "colspan", "padding", "uuencode", "xmlns", "endobj")
bad, empty, sizes = Counter(), 0, []
used = {a for t, d, _ in pairs for a in name[t, d.replace("-", "")]} | {p for t, d, _ in pairs for a in name[t, d.replace("-", "")] if (p := prior(a))}
for a in used:
    f = R / "sec-filing-words" / f"{a}.json.gz"
    if not f.exists():
        continue
    c = words(a)
    sizes.append(sum(c.values()))
    empty += not c
    for w in MARK:
        bad[w] += c[w] >= 5
print(f"{len(used)} texts used, {empty} empty, words: least {min(sizes)}, middle {sorted(sizes)[len(sizes) // 2]}, most {max(sizes)}; five or more of a markup word:", dict(bad))

# --- insiders: 400 random (ticker, person, day) and 400 random reports the other way
raw = defaultdict(set)
izips = [z for z in sorted((R / "sec-insider-transactions").glob("*.zip")) if "2016" <= re.search(r"\d{4}q\d", z.name)[0] <= "2021q3"]
MON = {m: f"{i:02d}" for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}
for z in rnd.sample(izips, 6):
    rep = {r["ACCESSION_NUMBER"]: r for r in table(z, "SUBMISSION.tsv") if r["DOCUMENT_TYPE"] == "4"}
    who = defaultdict(set)
    for r in table(z, "REPORTINGOWNER.tsv"):
        if "irector" in r["RPTOWNER_RELATIONSHIP"] or "fficer" in r["RPTOWNER_RELATIONSHIP"]:
            who[r["ACCESSION_NUMBER"]].add(int(r["RPTOWNERCIK"]))
    q = re.search(r"\d{4}q\d", z.name)[0]
    for r in table(z, "NONDERIV_TRANS.tsv"):
        a = r["ACCESSION_NUMBER"]
        if r["TRANS_CODE"] in ("P", "S") and a in rep:
            d, m, y = rep[a]["FILING_DATE"].split("-")
            for person in who[a]:
                raw[q].add((rep[a]["ISSUERTRADINGSYMBOL"].strip().upper(), f"{y}-{MON[m]}-{int(d):02d}", person, 1 if r["TRANS_CODE"] == "P" else -1))
mine_rows = defaultdict(set)
for t in members & set(ins):
    for d, person, s in ins[t]:
        mine_rows[f"{d[:4]}q{(int(d[5:7]) - 1) // 3 + 1}"].add((t, d, person, s))
for q, rows in sorted(raw.items()):
    plain = {x for x in rows if x[0] in members and x[0] in ins}
    print(f"insiders {q}: {len(plain)} trades of members in the raw file under a plain ticker, {len(plain - mine_rows[q])} of them missing here; "
          f"{len(mine_rows[q])} here, {len(mine_rows[q] - rows)} written another way in the raw file")
