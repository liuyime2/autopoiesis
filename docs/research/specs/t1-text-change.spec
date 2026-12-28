# Round 4: what companies write, and what their managers do with their own money. One of two signals fixed together.
# Registered 2026-12-28, before any filing text or insider report was downloaded.
# Known before: Cohen, Malloy and Nguyen ("Lazy Prices", 1995-2014) report that companies whose reports change from a year
# before go on to trail those whose reports do not. No independent test on large stocks after 2014 was found.
# Three signals from the numbers in the same filings failed on this window (f1 to f3); this family counts them.
# Filings: the 10-K and 10-Q listed in the SEC's quarterly Financial Statement Data Sets, as first filed, no amendments, filed by
# 2025-10-31, for companies that were a top-500 member at any weekly reset. Ticker: the one in the company's own file name.
# Text: the form's main document only. Hidden data, scripts, styles and tables whose letters and digits are over 15% digits are
# removed, then the tags. A word is two or more letters a to z, in lower case. Numbers are not words.
# Measure (text_same): cosine similarity of the raw word counts with the same company's filing on the same form for the month 12
# months earlier, one month either way. Unknown if there is none, or if either text has under 500 words. Higher is better.
# A filing is used from the session after the day it was filed, for 150 sessions. A member without the measure takes no view.
# Order of work: coverage first, without a return. Coverage is the share of (member, weekly reset) pairs on DEV with the measure.
# Below 70% the test is not run and the reason is written down. Fixes to reading the files are allowed only before any return is read.
hypothesis: companies whose reports read like the year before go on to beat those whose reports changed
family: filings
instrument: top 500 US equities by dollar volume, point in time, exchange-traded products left out
interval: 1Day
window_start_utc: 2021-08-02T00:00:00Z
window_end_utc: 2025-10-31T23:59:59Z
primary_metric: mean daily market-adjusted return of the neutral weights, per dollar of gross exposure
expected_trades: 214
trials_in_family: 5
filings: filing-texts.json
signal: {"combine": "sum", "terms": [{"field": "text_same", "window": 252, "sign": 1}]}
rule: tools/signal_breadth.py; PASS on dev iff one-sided p < 0.05 / 5, then CONFIRM once on 2017-01-03..2021-07-30, Holm over everything confirmed
not_claimed: a tradable profit. The test needs short positions; a pass leads to a separate long-only test after 10 bps a dollar
ledger_ref: none
