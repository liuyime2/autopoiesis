# Do shares that more large managers hold than a quarter before go on to do better? Registered 2026-12-31, before any return was read together with it.
# Source: the SEC's Form 13F data sets, filings of 2017-07 to 2025-08, holdings of 2017-06-30 to 2025-06-30. Public information that may be copied.
# Measure (holders_change): of the managers that reported for two quarters in a row, how many more hold the share now, as a part of all of them. After Chen, Hong and
# Stein (2002), who counted mutual funds; these reports are of all managers of $100 million or more. Fixed before coverage was looked at. No other form of it was tried.
# First reports filed within 48 days, shares only, no options, no amendments. A company that changed its security number is one company. Used from the session after
# day 49 of the next quarter. Known for at most 150 sessions.
# Known before: they report 6.4% in the year after for the top tenth less the bottom, 5.0% after size, value and momentum. Later work disagrees: Nagel (2005) finds no relation on
# average over more years, Lehavy and Sloan (2008) the opposite sign once the next change is known. It is more likely to fail than to pass.
# Whoever chose the source knows of the world until 2026-10. The direction and the form are therefore those of the paper, and nothing was tuned.
# Before it: 173 signal trials and seven looks at these years. The level is not corrected for them, since this look may only choose, never prove.
# Checked without a return: 99% of members have a score, 0.49 like the return of the past year at most. On SYNTHETIC effects of 4% a year
# 80.7% of 384 worlds pass with the program that takes the look (88% in a first check with a shorter lead-in), just over the 80% asked; none of 96 passes without an effect.
hypothesis: companies that more large managers hold than a quarter before go on to beat those that fewer hold
family: holdings
instrument: US equities by dollar volume, point in time, exchange-traded products left out: the 500 largest in 2018-2021, the 1,500 largest in 2022-2025
interval: 1Day
window_start_utc: 2018-03-01T00:00:00Z
window_end_utc: 2025-10-31T23:59:59Z
judged_from: 2018-03-01
setting: {"ranks": [0, 1500], "even_risk": true, "bps": 20, "factors": 20, "also": ["text_learned", "releases_learned", "holders_change"]}
signal: {"terms": [{"field": "holders_change", "window": 252, "sign": 1}]}
level: 0.05
primary_metric: mean daily return of the neutral weights per dollar of gross exposure, after 20 bps on every dollar traded; 21-session blocks, one-sided, both periods in one row
expected_trades: 340
rule: tools/rounds.py signal, once; PASS iff one-sided p < 0.05 and both halves are above zero. NO closes this source: no other form of it is tried
if_pass: it joins the learned portfolio as a published signal, and one more look asks if the account keeps more than 0.9% a year after market risk, with both halves above zero
not_claimed: a tradable profit. This holds short positions, which the account may not
ledger_ref: none
