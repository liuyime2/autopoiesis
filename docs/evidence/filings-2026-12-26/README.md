# Round 3: do company accounts predict which large stocks do better? (2026-12-26)

**Not shown.** Three published signals from company accounts were registered before any filing was downloaded
([`f1`](../../research/specs/f1-cash-profit.spec), [`f2`](../../research/specs/f2-accruals.spec),
[`f3`](../../research/specs/f3-profit-change.spec)). Each was run once on 2021-08-02 to 2025-10-31, on the top 500 US stocks,
with common risk removed. None passed, so the confirmation window (2017 to 2021-07) was not opened.

| Signal | A year, per dollar held | t | One-sided p (needs < 0.0167) | First / second half | After 10 bps | Members covered |
|---|---:|---:|---:|---:|---:|---:|
| Cash profit: operating cash flow over assets | +0.99% (s.e. 1.48) | 0.67 | 0.25 | +4.30 / -2.47 | +0.41% | 85.5% |
| Accruals: income not matched by cash (low is good) | +0.78% (s.e. 1.48) | 0.53 | 0.30 | +2.23 / -0.70 | +0.17% | 84.5% |
| Profit change: yearly income against the year before | +1.53% (s.e. 1.55) | 0.99 | 0.16 | +1.88 / +1.49 | +0.85% | 82.6% |

**What it means.** All three lean the way the literature says, and none by more than chance does. True effects above
about 3.2% to 4.1% a year per dollar held are unlikely (one-sided 95%). Smaller ones cannot be told from zero in four years, and the test is long
and short, which this account cannot be. The third is positive in both halves; it is not carried further, because picking the best of three
after seeing them is what the correction is there to stop.

**Data.** The SEC's quarterly Financial Statement Data Sets, 2019 Q3 to 2025 Q4: 151,066 10-K and 10-Q filings as first filed,
none after 2025-10-31. A filing is used from the session after its day. Members without a measure score zero. They are mostly
foreign companies that file neither form (ASML, TSM, BABA) and some whose file name is not their ticker (GOOGL, BRK.B, NET).

**Limits.** Three signals are not all that filings hold: their text was not read. These numbers are slow-moving and were known effects,
so this says nothing about a model that reads the filings.

**To repeat:** `python tools/fetch_filings.py --from 2019q3 --to 2025q4` with `AUTOPOIESIS_SEC_CONTACT` set, then
`make signal-breadth PHASE=dev SPEC=...`. `results/` holds the outputs, `trials.jsonl` the ledger rows.
