# Round 3: company accounts, one of three signals fixed together. Registered 2026-12-26, before any filing was downloaded.
# Known before: these three are published effects (cash profitability, accruals, earnings momentum), reported to have
# weakened in large stocks. The published profitability portfolio was seen in this project (+2.25% a year since 2016, t 1.87).
# The accounts are the SEC's quarterly Financial Statement Data Sets: 10-K and 10-Q as first filed, no amendments, matched by
# the ticker in the company's own file name. A filing is used from the session after the day it was filed, for 150 sessions.
# Order of work: coverage first, without a return. Coverage is the share of (member, weekly reset) pairs on DEV with the measure.
# Below 70% the test is not run and the reason is written down. Fixes to reading the files are allowed only before any return is read.
hypothesis: companies whose yearly income rose, measured on assets, go on to beat those whose income fell
family: filings
instrument: top 500 US equities by dollar volume, point in time, exchange-traded products left out
interval: 1Day
window_start_utc: 2021-08-02T00:00:00Z
window_end_utc: 2025-10-31T23:59:59Z
primary_metric: mean daily market-adjusted return of the neutral weights, per dollar of gross exposure
expected_trades: 214
trials_in_family: 3
filings: filings.json
signal: {"combine": "sum", "terms": [{"field": "profit_change", "window": 252, "sign": 1}]}
rule: tools/signal_breadth.py; PASS on dev iff one-sided p < 0.05 / 3, then CONFIRM once on 2017-01-03..2021-07-30, Holm over everything confirmed
not_claimed: a tradable profit. The test needs short positions; a pass leads to a separate long-only test after 10 bps a dollar
ledger_ref: none
