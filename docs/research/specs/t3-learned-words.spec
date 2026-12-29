# Words learned from what followed earlier filings. Registered 2026-12-29, before this table was read together with a real return.
# Known before: how alike a filing is to the year before (t1) had p 0.17 on 2021-08..2025-10. No model of single words was tried.
# Model (src/autopoiesis/research/text_model.py): each 10-K and 10-Q is the change of the square root of every word's share against the same form a year
# earlier; words in at least 20% of the filings before 2018. On the first day of each quarter a ridge regression, believed to explain 1% of the
# outcome, is fitted to every filing whose outcome is complete, and scores the filings of that quarter. Outcome: the return over the 12 weekly
# resets after the filing can be used, common risk removed, over its volatility. Portfolio: dollar neutral, a quarter of the way to its new weights a week.
# Setting it up used real filings and returns with each company given another's filings, and planted effects: nothing works -> passes 0 of 20; one
# s.d. of the words worth 8% a year for a quarter -> passes 30%, p < 0.05 in 55%; 4% -> 0% and 10%. So a small effect would be missed. The plan
# said 21 sessions for the outcome and all the way each week; both were changed on planted effects, before a real pairing was read.
# Seen by mistake before registration, in a rehearsal with shuffled words: the two comparisons below were not shuffled, so their real results over
# 2018-01..2025-10 were read: likeness +0.39% a year after cost, figures alone +0.65%, both far inside their error. Nothing here was changed after it.
hypothesis: the words that came before good and bad returns in earlier filings tell which companies will do better after cost
family: learned-text
source: filings
instrument: top 500 US equities by dollar volume, point in time, exchange-traded products left out, the $5 rule on raw closes
interval: 1Day
window_start_utc: 2017-01-04T00:00:00Z
window_end_utc: 2025-10-31T23:59:59Z
judged_from: 2018-01-02
primary_metric: mean daily return per dollar of gross exposure, after 10 bps on every dollar traded; 21-session blocks, one-sided
expected_trades: 390
changes_sha256: 71b40442a61b
beside: [["filings-2016.json", "filing-texts-2016.json"], ["filings.json", "filing-texts.json"]]
level: 0.01
rule: tools/text_model.py history, once; PASS iff one-sided p < 0.01 (five sources of signals are tested in this plan) and both halves are above zero
not_tests: likeness to the year before and the figures alone, over the same sessions, are reported for information
not_claimed: a tradable profit. This holds short positions, which the account may not
ledger_ref: none
