# Round 4: do changed reports, or insiders' own trades, predict which large stocks do better? (2026-12-28)

**Not shown.** Two signals were registered before their data was requested ([`t1`](../../research/specs/t1-text-change.spec),
[`t2`](../../research/specs/t2-insider-net.spec)). Each was run once on 2021-08-02 to 2025-10-31, on the top 500 US stocks, with common
risk removed. With the three earlier filing signals they make five tests, so each needed p < 0.01. Neither came near it, and the
confirmation window (2017 to 2021-07) was not opened.

| Signal | A year, per dollar held | t | One-sided p | First / second half | After 10 bps | Members covered |
|---|---:|---:|---:|---:|---:|---:|
| Reports that read like the year before | +1.17% (s.e. 1.24) | 0.95 | 0.17 | -2.06 / +4.85 | +0.25% | 85.6% |
| Directors and officers as net buyers | +0.66% (s.e. 1.29) | 0.51 | 0.31 | +1.53 / -0.52 | -0.04% | 84.4% |

**What it means.** Both lean the published way and change sign between the halves. True effects above about 3.3% and 2.8% a year per
dollar held are unlikely (one-sided 95%). Only 20.3% of member-weeks have any insider who bought, so `t2` is mostly a test of who sells.

**A reading error, found before the test.** The first download of the filing texts kept what followed the form in the same chunk, so
styles and data were counted as words in 1,530 of 19,089 filings. Coverage was fine and an independent recount agreed on all 300
pairs, because both read the same wrong counts. The list of least-alike filings gave it away: Garmin at 0.03. All texts were fetched
again and no filing shows the sign now; the least alike are companies that had just gone public by merger (SoFi, Lucid). No return had
been read for `t1`. `t2` uses other files.

**Checked before any return was read:** coverage, an independent recount of 400 member-weeks (`t2`) and 300 filings (`t1`), and for `t2` its
direction and power with company labels shuffled. The shuffled runs had a standard error of 0.87%, the real one 1.29%, so the power
in `results/power-insiders.txt` is too favourable.

**To repeat:** `python tools/fetch_filing_texts.py` (needs the data sets of `fetch_filings.py`) and `python tools/fetch_insiders.py --from
2021q1 --to 2025q4`, both with `AUTOPOIESIS_SEC_CONTACT` set, then `make signal-breadth PHASE=dev SPEC=...`. `trials.jsonl` holds the ledger rows.
