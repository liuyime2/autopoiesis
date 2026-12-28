# Round 4: what companies write, and what their managers do with their own money. One of two signals fixed together.
# Registered 2026-12-28, before any filing text or insider report was downloaded.
# Known before: purchases by managers have been followed by gains in many studies, less so in large companies. Sales say little,
# since most are for pay or by plan. Purchases are rare in large companies, so this test may see little; that is accepted here.
# Three signals from the numbers in company accounts failed on this window (f1 to f3); this family counts them.
# Reports: the SEC's quarterly Insider Transactions Data Sets, original Form 4 only, filed by 2025-10-31, matched by the ticker the
# report itself gives. Persons: those the report marks as a director or an officer. Transactions: code P (bought) and S (sold)
# in the open market or privately, in shares, not derivatives. Sales under a trading plan are not told apart.
# Measure (insider_net): over the reports filed in the last 126 sessions, (persons who bought - persons who sold) / persons who
# did either. Unknown if nobody did. Higher is better. A report is used from the session after the day it was filed.
# Companies with the same value get the same score: the mean of the scores their places would have had.
# Order of work: coverage first, without a return. Coverage is the share of (member, weekly reset) pairs on DEV with the measure.
# Below 70% the test is not run and the reason is written down. The share with any buyer is reported and decides nothing.
# Fixes to reading the files are allowed only before any return is read.
hypothesis: companies whose directors and officers are net buyers of their own shares go on to beat those whose are net sellers
family: filings
instrument: top 500 US equities by dollar volume, point in time, exchange-traded products left out
interval: 1Day
window_start_utc: 2021-08-02T00:00:00Z
window_end_utc: 2025-10-31T23:59:59Z
primary_metric: mean daily market-adjusted return of the neutral weights, per dollar of gross exposure
expected_trades: 214
trials_in_family: 5
insiders: insiders.json
signal: {"combine": "sum", "terms": [{"field": "insider_net", "window": 126, "sign": 1}]}
rule: tools/signal_breadth.py; PASS on dev iff one-sided p < 0.05 / 5, then CONFIRM once on 2017-01-03..2021-07-30, Holm over everything confirmed
not_claimed: a tradable profit. The test needs short positions; a pass leads to a separate long-only test after 10 bps a dollar
ledger_ref: none
